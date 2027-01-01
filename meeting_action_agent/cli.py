"""Interactive CLI with persistent sessions, long-term memory and human approval.

    python -m meeting_action_agent.cli                 # new session
    python -m meeting_action_agent.cli --session ID    # resume a saved session
    python -m meeting_action_agent.cli --file samples/sample2_en.md

Type or paste a transcript, then an empty line to send. Ctrl+D to quit.
When the agent wants to send a follow-up, you are asked to approve (y/n).
"""

import argparse
import asyncio
import sys
import uuid

from google.adk.runners import Runner
from google.genai import types

from .agent import app
from .memory import build_memory_service, build_session_service

CONFIRM_CALL = "adk_request_confirmation"


def _read_message() -> str | None:
    print("\nYou (paste text, then an empty line):", flush=True)
    lines = []
    for line in sys.stdin:
        if not line.strip() and lines:
            break
        lines.append(line.rstrip("\n"))
    return "\n".join(lines).strip() if lines else None


async def _turn(runner: Runner, user_id: str, session_id: str, message: types.Content) -> None:
    pending = []
    async for event in runner.run_async(user_id=user_id, session_id=session_id, new_message=message):
        for call in event.get_function_calls() or []:
            if call.name == CONFIRM_CALL:
                pending.append(call)
        if event.is_final_response() and event.content and event.content.parts:
            text = "".join(p.text or "" for p in event.content.parts)
            if text.strip():
                print(f"\n[{event.author}]\n{text}", flush=True)
    for call in pending:
        original = (call.args or {}).get("originalFunctionCall", {}) or {}
        args = original.get("args", {})
        print(f"\nApproval needed: {original.get('name', 'tool')} -> {args.get('recipient', '')}\n"
              f"Subject: {args.get('subject', '')}\n{args.get('body', '')}", flush=True)
        answer = input("Approve? [y/N] ").strip().lower() == "y"
        reply = types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(
            id=call.id, name=CONFIRM_CALL, response={"confirmed": answer}))])
        await _turn(runner, user_id, session_id, reply)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user", default="local-user")
    parser.add_argument("--session", help="resume an existing session id")
    parser.add_argument("--file", help="send this transcript file as the first message")
    args = parser.parse_args()

    session_service = build_session_service()
    runner = Runner(app=app, session_service=session_service, memory_service=build_memory_service())
    session_id = args.session or f"s-{uuid.uuid4().hex[:8]}"
    if not await session_service.get_session(app_name=app.name, user_id=args.user, session_id=session_id):
        await session_service.create_session(app_name=app.name, user_id=args.user, session_id=session_id)
    print(f"Session: {session_id} (resume later with --session {session_id})")

    first = open(args.file, encoding="utf-8").read() if args.file else None
    while True:
        text = first or _read_message()
        first = None
        if not text:
            break
        await _turn(runner, args.user, session_id, types.Content(role="user", parts=[types.Part(text=text)]))


if __name__ == "__main__":
    asyncio.run(main())
