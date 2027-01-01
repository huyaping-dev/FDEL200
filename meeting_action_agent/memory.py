"""Session, memory and context-window services.

- Sessions are persisted in SQLite (DatabaseSessionService), so a conversation
  and its state survive restarts. Swap the URL for Cloud SQL / AlloyDB in prod.
- Long-term memory is a SQLite full-text memory service. Every processed
  meeting is written to memory asynchronously (after_agent_callback), so later
  questions like "what is still open for Acme?" can be answered across meetings.
- History compaction (EventsCompactionConfig) summarises older turns so long
  conversations stay inside the context window and token costs stay bounded.
"""

import logging
import os
import pathlib

from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps.app import EventsCompactionConfig
from google.adk.memory.base_memory_service import BaseMemoryService
from google.adk.sessions import BaseSessionService

DATA_DIR = pathlib.Path(os.getenv("AGENT_DATA_DIR", pathlib.Path(__file__).resolve().parent.parent / "data"))

# Summarise every 4 user turns, keep 1 turn of overlap for continuity.
COMPACTION_CONFIG = EventsCompactionConfig(compaction_interval=4, overlap_size=1)

# Context caching: each agent's stable prefix (system instruction + tools) is cached,
# so transfers between agents and repeated turns don't re-send the whole prompt.
CACHE_CONFIG = ContextCacheConfig(cache_intervals=10, ttl_seconds=1800, min_tokens=2048)

log = logging.getLogger("meeting_agent.memory")


def build_session_service(db_path: pathlib.Path | None = None) -> BaseSessionService:
    """Persistent session store (SQLite file)."""
    from google.adk.sessions import DatabaseSessionService

    path = pathlib.Path(db_path or DATA_DIR / "sessions.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    return DatabaseSessionService(db_url=f"sqlite+aiosqlite:///{path}")


def build_memory_service(db_path: pathlib.Path | None = None) -> BaseMemoryService:
    """Long-term, searchable memory across sessions (SQLite FTS, falls back to in-memory)."""
    path = pathlib.Path(db_path or DATA_DIR / "memory.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from google.adk.memory._sqlite_memory_service import SqliteMemoryService

        return SqliteMemoryService(db_path=path)
    except Exception:  # pragma: no cover - depends on ADK build
        from google.adk.memory.in_memory_memory_service import InMemoryMemoryService

        log.warning("SqliteMemoryService unavailable; using in-memory memory service")
        return InMemoryMemoryService()


async def save_meeting_to_memory(callback_context: CallbackContext) -> None:
    """after_agent_callback: asynchronously ingest the finished session into long-term memory.

    Also keeps a short, durable summary of the last processed meeting in session
    state so follow-up questions in the same session do not need a memory search.
    """
    state = callback_context.state
    final = state.get("final_register") or ""
    if final:
        state["last_meeting_summary"] = str(final)[:2000]
        state["meetings_processed"] = int(state.get("meetings_processed", 0) or 0) + 1
    try:
        await callback_context.add_session_to_memory()
    except Exception as exc:  # memory is best-effort; never fail the user request
        log.warning("memory ingestion skipped: %s", exc)
    return None
