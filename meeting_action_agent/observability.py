"""Observability: structured JSON logs, intent-vs-outcome capture, and tracing.

- Every event is a single JSON line (stderr and logs/telemetry.jsonl) with a
  shared invocation_id, so logs, traces and evals can be joined.
- "intent" is recorded when a request arrives; "outcome" when it finishes
  (items extracted, TBD owners, PII redactions, injection flags, tools used,
  latency, tokens). Comparing the two shows whether the agent did what was asked.
- OpenTelemetry spans are emitted for every tool call (ADK also emits its own
  agent/model spans on the same tracer provider). Export goes to OTLP (e.g.
  Cloud Trace via an OTel collector) when OTEL_EXPORTER_OTLP_ENDPOINT is set,
  otherwise to logs/traces.jsonl.
- Privacy: raw transcript text is never logged, only sizes and labels.
"""

import json
import logging
import os
import pathlib
import time
from typing import Any, Optional, Sequence

from google.adk.plugins import BasePlugin
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult

LOG_DIR = pathlib.Path(os.getenv("AGENT_LOG_DIR", pathlib.Path(__file__).resolve().parent.parent / "logs"))
SERVICE_NAME = "meeting-action-agent"

_logger = logging.getLogger("meeting_agent.telemetry")


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": round(record.created, 3), "level": record.levelname, "service": SERVICE_NAME}
        payload.update(getattr(record, "payload", {}) or {"message": record.getMessage()})
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging() -> logging.Logger:
    if _logger.handlers:
        return _logger
    _logger.setLevel(logging.INFO)
    _logger.propagate = False
    fmt = _JsonFormatter()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(LOG_DIR / "telemetry.jsonl", encoding="utf-8")
    file_handler.setFormatter(fmt)
    _logger.addHandler(file_handler)
    if os.getenv("TELEMETRY_STDERR", "0") == "1":
        stream = logging.StreamHandler()
        stream.setFormatter(fmt)
        _logger.addHandler(stream)
    return _logger


def log_event(event: str, **fields: Any) -> None:
    setup_logging().info(event, extra={"payload": {"event": event, **fields}})


class JsonFileSpanExporter(SpanExporter):
    """Writes finished spans as JSON lines (local fallback when no OTLP endpoint)."""

    def __init__(self, path: pathlib.Path):
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        with self._path.open("a", encoding="utf-8") as f:
            for s in spans:
                ctx = s.get_span_context()
                f.write(json.dumps({
                    "name": s.name,
                    "trace_id": format(ctx.trace_id, "032x"),
                    "span_id": format(ctx.span_id, "016x"),
                    "parent_id": format(s.parent.span_id, "016x") if s.parent else None,
                    "start_ns": s.start_time,
                    "duration_ms": round((s.end_time - s.start_time) / 1e6, 2) if s.end_time else None,
                    "status": s.status.status_code.name,
                    "attributes": dict(s.attributes or {}),
                }, default=str) + "\n")
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


def setup_tracing() -> None:
    """Installs a global tracer provider once (no-op if one is already configured)."""
    if os.getenv("TRACING_ENABLED", "1") != "1":
        return
    if isinstance(trace.get_tracer_provider(), TracerProvider):
        return
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    exporter: SpanExporter
    if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            exporter = OTLPSpanExporter()
        except ImportError:
            exporter = JsonFileSpanExporter(LOG_DIR / "traces.jsonl")
    else:
        exporter = JsonFileSpanExporter(LOG_DIR / "traces.jsonl")
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)


def classify_intent(text: str) -> str:
    """Cheap, deterministic intent label for telemetry (never logs the text itself)."""
    t = text.lower()
    if text.count("\n") >= 3 and any(k in t for k in ("attendee", "参会", "meeting", "会议", "transcript", "转写")):
        return "extract_action_register"
    if any(k in t for k in ("send", "notify", "email", "发送", "通知", "提醒")):
        return "send_followup"
    if any(k in t for k in ("prefer", "format", "json", "language", "偏好", "格式")):
        return "set_preferences"
    if any(k in t for k in ("open", "previous", "last meeting", "still", "之前", "上次", "未完成", "待办")):
        return "recall_memory"
    return "other"


class ObservabilityPlugin(BasePlugin):
    """ADK plugin: JSON logs + OTel spans for every request, model call and tool call."""

    def __init__(self) -> None:
        super().__init__(name="observability")
        self._tracer = trace.get_tracer("meeting_action_agent")
        self._runs: dict[str, dict[str, Any]] = {}
        self._tool_spans: dict[str, tuple[Any, float]] = {}

    def _run(self, invocation_id: str) -> dict[str, Any]:
        return self._runs.setdefault(invocation_id, {
            "start": time.perf_counter(), "tools": [], "agents": [], "prompt_tokens": 0,
            "output_tokens": 0, "intent": "unknown", "stats": {}, "errors": 0,
        })

    async def on_user_message_callback(self, *, invocation_context, user_message) -> Optional[Any]:
        text = "".join(p.text or "" for p in (user_message.parts or []))
        run = self._run(invocation_context.invocation_id)
        run["intent"] = classify_intent(text)
        log_event(
            "intent",
            invocation_id=invocation_context.invocation_id,
            session_id=invocation_context.session.id,
            user_id=invocation_context.user_id,
            intent=run["intent"],
            input_chars=len(text),
        )
        return None

    async def before_agent_callback(self, *, agent, callback_context) -> Optional[Any]:
        self._run(callback_context.invocation_id)["agents"].append(agent.name)
        return None

    async def after_model_callback(self, *, callback_context, llm_response) -> Optional[Any]:
        usage = getattr(llm_response, "usage_metadata", None)
        run = self._run(callback_context.invocation_id)
        prompt = int(getattr(usage, "prompt_token_count", 0) or 0)
        output = int(getattr(usage, "candidates_token_count", 0) or 0)
        run["prompt_tokens"] += prompt
        run["output_tokens"] += output
        log_event("model_call", invocation_id=callback_context.invocation_id,
                  agent=callback_context.agent_name, prompt_tokens=prompt, output_tokens=output)
        return None

    async def before_tool_callback(self, *, tool, tool_args, tool_context) -> Optional[dict]:
        span = self._tracer.start_span(f"tool.{tool.name}", attributes={
            "tool.name": tool.name,
            "tool.arg_keys": ",".join(sorted(tool_args)),
            "agent.name": tool_context.agent_name,
            "invocation.id": tool_context.invocation_id,
        })
        self._tool_spans[tool_context.function_call_id or tool.name] = (span, time.perf_counter())
        self._run(tool_context.invocation_id)["tools"].append(tool.name)
        return None

    async def after_tool_callback(self, *, tool, tool_args, tool_context, result) -> Optional[dict]:
        status = result.get("status", "ok") if isinstance(result, dict) else "ok"
        span, start = self._tool_spans.pop(tool_context.function_call_id or tool.name, (None, time.perf_counter()))
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        if span is not None:
            span.set_attribute("tool.status", status)
            span.set_attribute("tool.latency_ms", latency_ms)
            span.end()
        run = self._run(tool_context.invocation_id)
        if tool.name == "validate_action_items" and isinstance(result, dict):
            run["stats"] = result.get("stats", {})
        log_event("tool_call", invocation_id=tool_context.invocation_id, agent=tool_context.agent_name,
                  tool=tool.name, status=status, latency_ms=latency_ms)
        return None

    async def on_tool_error_callback(self, *, tool, tool_args, tool_context, error) -> Optional[dict]:
        self._run(tool_context.invocation_id)["errors"] += 1
        span, _ = self._tool_spans.pop(tool_context.function_call_id or tool.name, (None, 0))
        if span is not None:
            span.record_exception(error)
            span.end()
        log_event("tool_error", invocation_id=tool_context.invocation_id, tool=tool.name, error=type(error).__name__)
        return {"status": "error", "error": str(error), "recovery_hint": "The tool failed unexpectedly; check the arguments and retry once."}

    async def after_run_callback(self, *, invocation_context) -> None:
        run = self._runs.pop(invocation_context.invocation_id, None) or self._run(invocation_context.invocation_id)
        state = invocation_context.session.state
        log_event(
            "outcome",
            invocation_id=invocation_context.invocation_id,
            session_id=invocation_context.session.id,
            intent=run["intent"],
            agents=run["agents"],
            tools=run["tools"],
            action_items=run["stats"].get("valid"),
            tbd_owner=run["stats"].get("tbd_owner"),
            pii_redactions=state.get("pii_redactions", 0),
            injection_flagged=bool(state.get("injection_flagged")),
            tool_errors=run["errors"],
            prompt_tokens=run["prompt_tokens"],
            output_tokens=run["output_tokens"],
            duration_ms=round((time.perf_counter() - run["start"]) * 1000, 1),
        )
