# AGENTS.md — guidance for coding agents working on this repo

## What this is
An ADK (Python) agent that turns meeting transcripts (Chinese or English) into an
action register: action items (owner, task, due date), decisions, risks, open questions.

## Layout
- `meeting_action_agent/agent.py` — coordinator, pipeline (extractor → reviewer), follow-up agent, `app`
- `meeting_action_agent/memory.py` — SQLite sessions, long-term memory, compaction, context cache
- `meeting_action_agent/observability.py` — JSON logs, intent/outcome, OTel spans (ADK plugin)
- `meeting_action_agent/followup_tools.py` — preferences + human-approved notifications
- `meeting_action_agent/cli.py` — interactive runner with approval prompts
- `deploy/terraform/`, `Dockerfile`, `.github/workflows/ci.yml` — infrastructure and CI
- `meeting_action_agent/prompts.py` — instructions for every agent
- `meeting_action_agent/tools.py` — deterministic tools (dates, validation, formatting)
- `meeting_action_agent/schemas.py` — Pydantic contract for action items
- `meeting_action_agent/guardrails.py` — before_model / before_tool callbacks
- `tests/` — offline unit tests (pytest)
- `evals/` — end-to-end golden cases, harness, and `RESULTS.md`
- `samples/` — fictional transcripts only

## Rules
- Never commit `.env` or any API key. Use `.env.example` as the template.
- Samples and eval data must be fictional. No real company, customer, or personal data.
- Keep calendar maths, validation and formatting in code, not in the prompt.
- Every tool returns `{"status": ...}` and a `recovery_hint` on failure. Tools must not raise.
- Run `python -m pytest -q` after every change; run `python -m evals.run_evals` before pushing.
- Any tool with external side effects must use `FunctionTool(..., require_confirmation=True)`.
- Never log transcript text; log sizes and labels only.
