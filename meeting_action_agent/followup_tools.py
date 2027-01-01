"""Tools for the follow-up agent: user preferences and human-approved notifications."""

import datetime
import json
import os
import pathlib

from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext

OUTBOX = pathlib.Path(os.getenv("AGENT_OUTBOX", pathlib.Path(__file__).resolve().parent.parent / "outbox" / "notifications.jsonl"))


def save_output_preferences(output_format: str, language: str, tool_context: ToolContext) -> dict:
    """Saves the user's preferred report format and language for future sessions.

    Preferences are stored in user-scoped state ("user:" prefix), so they persist
    across sessions for the same user and are applied automatically next time.

    Args:
      output_format: "markdown" or "json".
      language: "en", "zh", or "auto" (match the transcript language).

    Returns:
      A dict with "status" and the saved preferences, or an error with a recovery hint.
    """
    if output_format not in ("markdown", "json"):
        return {"status": "error", "error": "output_format must be 'markdown' or 'json'", "recovery_hint": "Ask the user which of the two formats they want."}
    if language not in ("en", "zh", "auto"):
        return {"status": "error", "error": "language must be 'en', 'zh' or 'auto'", "recovery_hint": "Use 'auto' if the user did not specify."}
    tool_context.state["user:output_format"] = output_format
    tool_context.state["user:language"] = language
    return {"status": "ok", "saved": {"output_format": output_format, "language": language}}


def send_followup_notification(recipient: str, subject: str, body: str, tool_context: ToolContext) -> dict:
    """Sends a follow-up reminder about action items to one meeting participant.

    This is a high-stakes, externally visible action, so it is wrapped with
    require_confirmation=True: ADK pauses and asks the human to approve before
    the function runs. In this demo, "sending" appends the message to a local
    outbox file instead of contacting a real email or chat system.

    Args:
      recipient: Name of the participant, exactly as in the meeting transcript.
      subject: Short subject line, e.g. "Action items from Acme weekly (2026-11-18)".
      body: Message text listing the recipient's action items and due dates.

    Returns:
      A dict with "status" ("sent" or "error") and the outbox record id.
    """
    if not recipient.strip() or not body.strip():
        return {"status": "error", "error": "recipient and body are required", "recovery_hint": "Fill in the recipient name and the list of their action items."}
    if len(body) > 4000:
        return {"status": "error", "error": "body too long", "recovery_hint": "Keep the message under 4000 characters; list only this person's items."}
    OUTBOX.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "id": f"msg-{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%f')}",
        "sent_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "recipient": recipient.strip(),
        "subject": subject.strip(),
        "body": body.strip(),
        "session_id": getattr(getattr(tool_context, "session", None), "id", None),
    }
    with OUTBOX.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"status": "sent", "id": record["id"], "channel": "local-outbox (demo)"}


# Human-in-the-loop: ADK requests explicit user confirmation before running this tool.
send_followup_tool = FunctionTool(send_followup_notification, require_confirmation=True)
