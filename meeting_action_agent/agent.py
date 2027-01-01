"""Meeting Action Extractor: an ADK agent that turns transcripts into action registers."""

import os

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.genai import types

from .guardrails import before_model_guardrail, before_tool_guardrail
from .prompts import INSTRUCTION
from .tools import format_action_register, resolve_relative_date, validate_action_items

load_dotenv()

# Model routing: a stronger Flash model does the extraction (needs reasoning over
# messy dialogue); the evaluation judge uses a cheaper Flash-Lite model (see evals/).
AGENT_MODEL = os.getenv("AGENT_MODEL", "gemini-3.8-flash")

root_agent = Agent(
    name="meeting_action_agent",
    model=AGENT_MODEL,
    description=(
        "Extracts action items (owner, task, due date), decisions, risks and open "
        "questions from Chinese or English meeting transcripts."
    ),
    instruction=INSTRUCTION,
    tools=[resolve_relative_date, validate_action_items, format_action_register],
    before_model_callback=before_model_guardrail,
    before_tool_callback=before_tool_guardrail,
    generate_content_config=types.GenerateContentConfig(temperature=0.1),
)
