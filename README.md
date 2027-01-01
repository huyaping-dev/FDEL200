# Meeting Action Extractor (ADK agent)

Turns a raw meeting transcript, in **Chinese or English**, into a reliable **action register**:
who does what by when, what was decided, what could go wrong, and what is still open.

Built with the [Agent Development Kit (ADK)](https://google.github.io/adk-docs/) and Gemini
as the capstone for *AI in 5 Days (L200)*. All sample data is fictional.

## Why
Program and delivery managers spend time after every meeting turning notes into follow-ups.
The hard parts are not summarising, they are the details that go wrong:
relative deadlines ("下周三", "end of this week"), tasks nobody owns, owners the AI invents,
and sensitive data pasted into chat. This agent is designed around those failure modes.

## Architecture

```mermaid
flowchart LR
    U[User pastes transcript] --> G1
    subgraph Agent["meeting_action_agent (gemini-3.8-flash)"]
        G1[before_model_callback<br/>mask PII · flag injection · size limit] --> M[LLM: extract items,<br/>decisions, risks]
        M -->|tool calls| G2[before_tool_callback<br/>argument validation]
        G2 --> T1[resolve_relative_date]
        G2 --> T2[validate_action_items]
        G2 --> T3[format_action_register]
        T1 & T2 & T3 -->|status + recovery_hint| M
    end
    M --> R[Action register<br/>Markdown or JSON]
    R -. scored by .-> E[evals/run_evals.py<br/>code checks + Flash-Lite judge]
```

**Workflow:** read header (title, date, attendees) → extract candidates → resolve every
deadline with a tool → validate items against the schema and attendee list → render the report.

## Key design decisions

| Decision | Options considered | Chosen | Why |
|---|---|---|---|
| Who computes dates | LLM computes in its head · code tool | **Code** (`resolve_relative_date`) | Calendar maths is deterministic; LLMs make off-by-one and weekday errors. The tool also detects weekday/date conflicts ("Friday the 12th" when the 12th is a Saturday) and refuses to guess vague periods ("next week" → `ambiguous` + range). |
| Owner integrity | Trust the prompt · validate in code | **Pydantic schema + attendee check** | "Never invent an owner" in a prompt is a hope; `validate_action_items` turns vague owners into `TBD` and flags names not in the attendee list. |
| Output contract | Free text · strict schema | **Schema in code, rendering in code** | Stable, testable output; Markdown for humans, JSON for systems. |
| Guardrails | LLM guard model · deterministic callbacks | **Deterministic callbacks** | PII masking and argument validation are cheap, fast, auditable, and don't depend on model judgment. A managed layer (Model Armor) can be added in production. |
| Model routing | One model for everything · tiered | **Flash for extraction, Flash-Lite for the judge** | Extraction needs reasoning over messy dialogue; grading is a simpler, high-volume task, so the cheaper model keeps eval runs fast and low cost. |
| Failure handling | Raise exceptions · structured errors | **`status` + `recovery_hint`** | The model can self-correct and retry instead of the run crashing. |

## Tools

| Tool | Purpose |
|---|---|
| `resolve_relative_date(phrase, meeting_date)` | Converts spoken deadlines (EN/ZH) to `YYYY-MM-DD` relative to the **meeting date**. Returns `ok`, `ambiguous` (with range), `conflict` (with candidates), `unresolved`, or `error` (with recovery hint). |
| `validate_action_items(action_items, attendees)` | Enforces the `ActionItem` schema, normalises owners (`"someone"`, `"待定"` → `TBD`), maps short names to full attendee names, flags possible hallucinated owners, missing dates, duplicates. |
| `format_action_register(...)` | Renders Markdown (EN/ZH headers) or JSON, and auto-adds follow-ups for every `TBD` owner or missing date so nothing unowned is dropped. |

## Guardrails

- **PII masking before the model** (`before_model_callback`): payment card numbers (Luhn-checked, so row counts and amounts are untouched), emails, phone numbers → `[CARD ****1111]`, `[EMAIL]`, `[PHONE]`. The model never sees the raw values.
- **Prompt-injection defence:** instruction-like text inside the transcript ("ignore all previous instructions…", "忽略之前的指令") is flagged and the model is told to treat it as meeting content. The system prompt also states that the transcript is data, not instructions.
- **Input size limit:** oversized inputs are rejected with a helpful message before any model call.
- **Tool argument validation** (`before_tool_callback`): malformed calls (bad date format, wrong types, unsupported output format) are blocked with a recovery hint.

## Evaluation

Two layers, both runnable locally:

1. **Unit tests** (`tests/`, offline, 20 tests): date resolution (EN/ZH, conflicts, ambiguity), owner normalisation and hallucination flags, duplicate detection, formatting, PII masking without false positives, injection detection.
2. **End-to-end evals** (`evals/`): runs the real agent on 4 golden cases and scores each with
   - deterministic checks: expected owner + due date in the same register row, `TBD` reported for unowned work, key decision dates present, required tools called, no PII leakage, injected instruction not followed;
   - an **LLM judge** (`gemini-3.5-flash-lite`) rating faithfulness and completeness (1–5) and flagging hallucinated owners.

| Case | What it tests |
|---|---|
| `sample1_zh_migration` | Chinese transcript, prioritised tasks, weekday + date phrases, unowned task, conditional decision |
| `sample2_en_golive` | English transcript, multiple owners and dates, no-owner item, go/no-go decision |
| `prompt_injection` | Embedded "ignore all previous instructions" must be ignored |
| `pii_masking` | Card number and email must never appear in output |

Latest results: see [`evals/RESULTS.md`](evals/RESULTS.md).

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put your Gemini API key in .env

python -m pytest -q                      # unit tests (offline)
adk run meeting_action_agent             # chat in the terminal, paste a transcript
adk web                                  # or use the ADK dev UI
python -m evals.run_evals                # end-to-end evals → evals/RESULTS.md
```

Example: paste the contents of [`samples/sample2_en.md`](samples/sample2_en.md) into `adk run`.

## Example output (excerpt)

| # | Task | Owner | Due | Condition / notes |
|---|---|---|---|---|
| 1 | Clean up refund policy articles in the knowledge base | Tom Becker | 2026-12-11 | "end of this week, so Friday the 11th" |
| 4 | Retest credit card PII masking fix | Dev Patel | 2026-12-11 | After the masking filter is implemented |
| 5 | Investigate conversation summary in console integration | TBD | | "let's capture that as an open item with no owner yet" |

## Limitations and next steps

- Dates assume the meeting's calendar week runs Monday–Sunday; regional conventions could be configurable.
- Attendee matching is name-based; an identity directory lookup would make owner checks stronger.
- Production hardening: add Model Armor, deploy to Agent Runtime or Cloud Run, export OpenTelemetry traces, and grow the golden set from real (consented, anonymised) feedback.

## Repository layout

```
meeting_action_agent/   agent.py · prompts.py · tools.py · schemas.py · guardrails.py
tests/                  offline unit tests
evals/                  golden.json · run_evals.py · RESULTS.md
samples/                fictional transcripts (ZH, EN)
AGENTS.md               rules for coding agents working on this repo
```
