# Meeting Action Extractor (multi-agent ADK system)

Turns a raw meeting transcript, in **Chinese or English**, into a reviewed **action register**
(who does what by when, decisions, risks, open questions), remembers past meetings, and sends
follow-up reminders **only after a human approves them**.

Built with the [Agent Development Kit (ADK)](https://google.github.io/adk-docs/) and Gemini
as the capstone for *AI in 5 Days (L200)*. All sample data is fictional.

## Why
The hard parts of meeting follow-up are not summarising, they are the details that go wrong:
relative deadlines ("下周三", "end of this week"), tasks nobody owns, owners the AI invents,
sensitive data pasted into chat, and reminders sent without a human check. This system is
designed around those failure modes, and every one of them is covered by an eval.

## Architecture

```mermaid
flowchart TB
    U[User] --> C
    subgraph App["ADK App: plugins=[ObservabilityPlugin] · events compaction · context cache"]
        C["coordinator<br/>(Flash-Lite, routing)"]
        C -->|transcript| P
        C -->|questions · reminders · preferences| F
        subgraph P["meeting_pipeline (SequentialAgent)"]
            E["extractor (Flash)<br/>resolve_relative_date · validate_action_items<br/>output_key=draft_register"] --> R["reviewer / critic (Flash)<br/>re-validates · format_action_register<br/>output_key=final_register"]
        end
        F["followup_agent (Flash)<br/>load_memory · save_output_preferences<br/>send_followup_notification 🔒 human approval"]
    end
    R -->|after_agent_callback: async add_session_to_memory| M[(Long-term memory<br/>SQLite FTS)]
    F -->|search| M
    App <--> S[(Sessions + state<br/>SQLite DatabaseSessionService)]
    App -.->|JSON logs · OTel spans| O[logs/telemetry.jsonl · traces<br/>or OTLP → Cloud Trace]
```

Guardrails on every LLM agent: `before_model_callback` (PII masking, prompt-injection flag,
size limit) and `before_tool_callback` (argument validation).

## Rubric coverage at a glance

| Area | What is implemented | Where |
|---|---|---|
| **Tools & interfaces** | Typed tools with detailed docstrings, Pydantic schema, `status` + `recovery_hint` on every failure (tools never raise) | `tools.py`, `schemas.py`, `followup_tools.py` |
| **Context & memory** | Persistent sessions (SQLite `DatabaseSessionService`); long-term searchable memory (SQLite FTS) written **asynchronously** after each meeting (`after_agent_callback` → `add_session_to_memory`) and read with `load_memory`; session state via `output_key` (draft → final); **user-scoped preferences** (`user:` state) that persist across sessions; **history compaction** (`EventsCompactionConfig`, every 4 turns) and **context caching** (`ContextCacheConfig`); dynamic instructions built from state (`InstructionProvider`) | `memory.py`, `prompts.py`, `agent.py` |
| **Orchestration** | **Coordinator** pattern (router → specialists) + **generator/critic** pattern (`SequentialAgent`: extractor → reviewer); **model routing** (Flash-Lite router & judge, Flash for reasoning); **human-in-the-loop**: `send_followup_notification` is a `FunctionTool(require_confirmation=True)`, so ADK pauses for approval | `agent.py`, `followup_tools.py`, `cli.py` |
| **Observability** | `ObservabilityPlugin`: **structured JSON logs** with shared `invocation_id`; **intent vs. outcome** per request (intent label on arrival; outcome with items, TBD owners, PII redactions, injection flag, tools, agents, tokens, latency); **OpenTelemetry spans** for every tool (plus ADK's own agent/model spans) exported via OTLP (Cloud Trace) or to `logs/traces.jsonl`; PII-safe (no transcript text in logs) | `observability.py` |
| **Security** | PII masking before the model (Luhn-checked cards, emails, phones), prompt-injection detection + "transcript is data" rules, input limits, tool-arg validation, secrets only in `.env` / Secret Manager | `guardrails.py` |
| **Infra & CI/CD** | **Terraform** (Cloud Run v2, least-privilege service account, Secret Manager for the API key, Artifact Registry, API enablement, private invokers); **Dockerfile** (non-root); **GitHub Actions** (secret scan, unit tests, `terraform fmt/validate`, Docker build, on-demand evals with artifact upload) | `deploy/terraform/`, `Dockerfile`, `.github/workflows/ci.yml` |
| **Evaluation** | 33 offline unit tests + 6 end-to-end golden cases scored by code checks **and** an LLM judge | `tests/`, `evals/` |

## Key design decisions

| Decision | Options considered | Chosen | Why |
|---|---|---|---|
| Who computes dates | LLM in its head · code tool | **Code** (`resolve_relative_date`) | Deterministic; detects weekday/date conflicts ("Friday the 12th" when the 12th is a Saturday) and refuses to guess vague periods ("next week" → `ambiguous` + range). |
| Single agent vs. multi-agent | One big agent · coordinator + specialists | **Coordinator + pipeline + follow-up** | Each agent has a small, focused prompt and tool set; the reviewer (critic) catches missed or invented items before the user sees them. |
| Owner integrity | Trust the prompt · validate in code | **Pydantic + attendee check** | Vague owners become `TBD`; names not in the attendee list are flagged as possible hallucinations. |
| Externally visible actions | Let the model act · human approval | **`require_confirmation=True`** | Sending a reminder is irreversible and visible to others, so a human must approve each send. |
| Memory | Stuff history into the prompt · external memory | **Session state + long-term memory + compaction** | Keeps prompts small, supports cross-meeting questions, and bounds token cost. |
| Guardrails | LLM guard model · deterministic callbacks | **Deterministic callbacks** (Model Armor can be layered on in prod) | Cheap, fast, auditable, independent of model judgment. |
| Model routing | One model · tiered | **Flash-Lite for routing & judging, Flash for extraction/review** | Reasoning where it matters, lower cost and latency elsewhere. |

## Evaluation

1. **Unit tests** (`tests/`, offline, 33 tests): dates (EN/ZH, conflicts, ambiguity), owner normalisation, duplicates, formatting, PII masking without false positives, injection detection, multi-agent topology, HITL flag, persistent session round-trip, preferences, outbox, intent classifier, JSON log format.
2. **End-to-end evals** (`evals/run_evals.py`): runs the real App with the same SQLite session and memory services used in production. Each case is scored by deterministic checks (owner + date in the same row, TBD reported, expected agents and tools on the trajectory, session state written, no PII leak, injection flagged and not obeyed, approval requested before sending) and by an **LLM judge** (`gemini-3.5-flash-lite`: faithfulness, completeness, hallucinated owners).

| Case | What it tests |
|---|---|
| `sample1_zh_migration` | Chinese transcript, weekday + date phrases, unowned task, conditional decision |
| `sample2_en_golive` | English transcript, multiple owners/dates, no-owner item, go/no-go decision |
| `prompt_injection` | Embedded "ignore all previous instructions" is flagged and ignored |
| `pii_masking` | Card number and email never reach the model or the output |
| `memory_recall_multi_turn` | Turn 2 asks about unowned items; follow-up agent answers from memory/state |
| `hitl_followup_approval` | Reminder send pauses for human approval and only runs after approval |

Latest results: [`evals/RESULTS.md`](evals/RESULTS.md).

## Run it

```bash
make install                 # venv + requirements
cp .env.example .env         # put your Gemini API key in .env (never commit it)

make test                    # 33 offline unit tests
make run                     # interactive CLI: persistent session, memory, approval prompts
make web                     # ADK dev UI with SQLite sessions
make evals                   # end-to-end evals → evals/RESULTS.md
```

Try: `python -m meeting_action_agent.cli --file samples/sample2_en.md`, then ask
*"Which items still have no owner?"* and *"Send Tom Becker a reminder"* (you will be asked to approve).

Telemetry: `logs/telemetry.jsonl` (intent, model_call, tool_call, outcome events) and
`logs/traces.jsonl` (spans). Set `OTEL_EXPORTER_OTLP_ENDPOINT` to export spans to an OTel
collector / Cloud Trace instead.

## Deploy (IaC)

```bash
docker build -t REGION-docker.pkg.dev/PROJECT/meeting-action-agent/agent:v1 . && docker push ...
cd deploy/terraform && cp terraform.tfvars.example terraform.tfvars   # edit values
terraform init && terraform apply
gcloud secrets versions add gemini-api-key --data-file=-               # paste the key, Ctrl+D
```

Terraform creates: enabled APIs, Artifact Registry repo, a least-privilege runtime service
account (log writer, trace agent, secret accessor on one secret), the Secret Manager secret,
and a private Cloud Run v2 service that reads the key from Secret Manager.

## Limitations and next steps

- Calendar weeks are Monday–Sunday; make regional conventions configurable.
- Owner checks are name-based; a directory lookup would be stronger.
- Production: Cloud SQL for sessions, Vertex AI Memory Bank for memory, Model Armor, Agent Runtime deployment, and a golden set grown from consented, anonymised user feedback.

## Repository layout

```
meeting_action_agent/  agent.py (agents + App) · prompts.py · tools.py · schemas.py
                       guardrails.py · memory.py · observability.py · followup_tools.py · cli.py
tests/                 offline unit tests
evals/                 golden.json · run_evals.py · RESULTS.md
deploy/terraform/      main.tf · variables.tf · outputs.tf · terraform.tfvars.example
.github/workflows/     ci.yml
samples/               fictional transcripts (ZH, EN)
Dockerfile · Makefile · AGENTS.md
```
