# AGENTS.md — guidance for coding agents working on this repo

## What this is
An ADK (Python) agent that turns meeting transcripts (Chinese or English) into an
action register: action items (owner, task, due date), decisions, risks, open questions.

## Layout
- `meeting_action_agent/agent.py` — `root_agent` definition (model, tools, callbacks)
- `meeting_action_agent/prompts.py` — system instruction and workflow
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
