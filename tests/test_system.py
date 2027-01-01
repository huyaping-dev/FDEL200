"""Offline tests for memory wiring, observability and the follow-up tools."""

import asyncio
import json
import types as pytypes

import pytest

from meeting_action_agent import followup_tools, observability
from meeting_action_agent.agent import app, extractor_agent, followup_agent, meeting_pipeline, reviewer_agent, root_agent
from meeting_action_agent.memory import COMPACTION_CONFIG, build_memory_service, build_session_service


class FakeToolContext:
    def __init__(self):
        self.state = {}
        self.session = pytypes.SimpleNamespace(id="test-session")


# ---------- architecture ----------

def test_multi_agent_topology():
    assert [a.name for a in root_agent.sub_agents] == ["meeting_pipeline", "followup_agent"]
    assert [a.name for a in meeting_pipeline.sub_agents] == ["extractor", "reviewer"]
    assert extractor_agent.output_key == "draft_register"
    assert reviewer_agent.output_key == "final_register"


def test_hitl_tool_requires_confirmation():
    tool = next(t for t in followup_agent.tools if getattr(t, "name", "") == "send_followup_notification")
    assert tool._require_confirmation is True


def test_app_has_compaction_and_observability():
    assert app.events_compaction_config is COMPACTION_CONFIG
    assert COMPACTION_CONFIG.compaction_interval == 4
    assert any(p.name == "observability" for p in app.plugins)


def test_persistent_services_roundtrip(tmp_path):
    async def roundtrip():
        svc = build_session_service(tmp_path / "s.db")
        created = await svc.create_session(app_name="t", user_id="u", session_id="s1", state={"user:output_format": "json"})
        again = await build_session_service(tmp_path / "s.db").get_session(app_name="t", user_id="u", session_id="s1")
        return created, again

    created, again = asyncio.run(roundtrip())
    assert again is not None and again.state.get("user:output_format") == "json"
    assert build_memory_service(tmp_path / "m.db") is not None


# ---------- follow-up tools ----------

def test_preferences_saved_to_user_scope():
    ctx = FakeToolContext()
    r = followup_tools.save_output_preferences("json", "zh", ctx)
    assert r["status"] == "ok" and ctx.state == {"user:output_format": "json", "user:language": "zh"}


def test_preferences_reject_bad_values():
    r = followup_tools.save_output_preferences("pdf", "en", FakeToolContext())
    assert r["status"] == "error" and "recovery_hint" in r


def test_followup_writes_to_outbox(tmp_path, monkeypatch):
    outbox = tmp_path / "outbox.jsonl"
    monkeypatch.setattr(followup_tools, "OUTBOX", outbox)
    r = followup_tools.send_followup_notification("Tom Becker", "Reminder", "Clean up KB articles by 2026-12-11.", FakeToolContext())
    assert r["status"] == "sent"
    record = json.loads(outbox.read_text().splitlines()[0])
    assert record["recipient"] == "Tom Becker" and record["session_id"] == "test-session"


def test_followup_validates_input():
    assert followup_tools.send_followup_notification(" ", "s", "", FakeToolContext())["status"] == "error"


# ---------- observability ----------

@pytest.mark.parametrize("text,intent", [
    ("Meeting: Weekly\nAttendees: A, B\n00:00 A: hi\n00:01 B: hello\n", "extract_action_register"),
    ("Please send Tom a reminder", "send_followup"),
    ("Always give me JSON format", "set_preferences"),
    ("What is still open from the last meeting?", "recall_memory"),
])
def test_intent_classifier(text, intent):
    assert observability.classify_intent(text) == intent


def test_structured_log_is_json(tmp_path, monkeypatch):
    monkeypatch.setattr(observability, "LOG_DIR", tmp_path)
    observability._logger.handlers.clear()
    observability.log_event("outcome", invocation_id="i1", action_items=3)
    line = (tmp_path / "telemetry.jsonl").read_text().strip().splitlines()[-1]
    data = json.loads(line)
    assert data["event"] == "outcome" and data["action_items"] == 3 and data["service"] == "meeting-action-agent"
    observability._logger.handlers.clear()
