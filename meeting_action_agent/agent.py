"""Meeting Action Extractor: a multi-agent ADK system.

Architecture (see README):
    coordinator (Flash-Lite, routing)
      ├── meeting_pipeline  (SequentialAgent)
      │     ├── extractor  (Flash)  tools: resolve_relative_date, validate_action_items
      │     └── reviewer   (Flash)  tools: validate_action_items, format_action_register
      │                             after_agent: async save to long-term memory
      └── followup_agent   (Flash)  tools: load_memory, save_output_preferences,
                                          send_followup_notification (human approval)

Cross-cutting: PII/injection guardrails (before_model), argument validation
(before_tool), ObservabilityPlugin (JSON logs + OTel spans), history compaction.
"""

import os

from dotenv import load_dotenv
from google.adk.agents import Agent, SequentialAgent
from google.adk.apps import App
from google.adk.tools import load_memory
from google.genai import types

from .followup_tools import save_output_preferences, send_followup_tool
from .guardrails import before_model_guardrail, before_tool_guardrail
from .memory import CACHE_CONFIG, COMPACTION_CONFIG, save_meeting_to_memory
from .observability import ObservabilityPlugin, setup_logging, setup_tracing
from .prompts import COORDINATOR_INSTRUCTION, EXTRACTOR_INSTRUCTION, followup_instruction, reviewer_instruction
from .tools import format_action_register, resolve_relative_date, validate_action_items

load_dotenv()
setup_logging()
setup_tracing()

# Model routing: Flash for reasoning-heavy extraction and review; Flash-Lite for the
# cheap, high-volume routing step (and for the eval judge, see evals/).
AGENT_MODEL = os.getenv("AGENT_MODEL", "gemini-3.8-flash")
ROUTER_MODEL = os.getenv("ROUTER_MODEL", "gemini-3.5-flash-lite")
_PRECISE = types.GenerateContentConfig(temperature=0.1)

extractor_agent = Agent(
    name="extractor",
    model=AGENT_MODEL,
    description="Drafts action items, decisions, risks and open questions from a transcript.",
    instruction=EXTRACTOR_INSTRUCTION,
    tools=[resolve_relative_date, validate_action_items],
    output_key="draft_register",
    before_model_callback=before_model_guardrail,
    before_tool_callback=before_tool_guardrail,
    generate_content_config=_PRECISE,
)

reviewer_agent = Agent(
    name="reviewer",
    model=AGENT_MODEL,
    description="Critic: checks the draft against the transcript, fixes it, renders the register.",
    instruction=reviewer_instruction,
    tools=[resolve_relative_date, validate_action_items, format_action_register],
    output_key="final_register",
    before_model_callback=before_model_guardrail,
    before_tool_callback=before_tool_guardrail,
    after_agent_callback=save_meeting_to_memory,
    generate_content_config=_PRECISE,
)

meeting_pipeline = SequentialAgent(
    name="meeting_pipeline",
    description="Turns a pasted meeting transcript into a reviewed action register.",
    sub_agents=[extractor_agent, reviewer_agent],
)

followup_agent = Agent(
    name="followup_agent",
    model=AGENT_MODEL,
    description="Answers questions about previous meetings, saves preferences, and sends human-approved reminders.",
    instruction=followup_instruction,
    tools=[load_memory, save_output_preferences, send_followup_tool],
    before_model_callback=before_model_guardrail,
    before_tool_callback=before_tool_guardrail,
    generate_content_config=_PRECISE,
)

root_agent = Agent(
    name="coordinator",
    model=ROUTER_MODEL,
    description="Routes meeting requests to the right specialist agent.",
    instruction=COORDINATOR_INSTRUCTION,
    sub_agents=[meeting_pipeline, followup_agent],
    before_model_callback=before_model_guardrail,
    generate_content_config=types.GenerateContentConfig(temperature=0),
)

app = App(
    name="meeting_action_agent",
    root_agent=root_agent,
    plugins=[ObservabilityPlugin()],
    events_compaction_config=COMPACTION_CONFIG,
    context_cache_config=CACHE_CONFIG,
)
