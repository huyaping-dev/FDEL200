"""Deterministic tools used by the meeting action agent.

Design rule: anything that can be computed exactly (calendar maths, schema
checks, formatting) lives in code. The LLM is only used for what needs
language understanding (finding the commitments in a messy transcript).

Every tool returns a dict with a "status" key and, on failure, a
"recovery_hint" that tells the model how to retry instead of crashing.
"""

import calendar
import datetime
import json
import re
from typing import Optional

from pydantic import ValidationError

from .schemas import OWNER_PLACEHOLDERS, ActionItem

_WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

_EN_WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}
_ZH_WEEKDAYS = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_EN_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_RE_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_RE_ZH_DATE = re.compile(r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*[日号號]")
_RE_EN_MONTH_DAY = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b"
)
_RE_EN_DAY_MONTH = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\b"
)
_RE_EN_DAY_ONLY = re.compile(r"\bthe\s+(\d{1,2})(?:st|nd|rd|th)\b")
_RE_ZH_WEEKDAY = re.compile(r"(下下|下|这|這|本|上)?\s*(?:个|個)?\s*(?:周|週|星期|礼拜|禮拜)\s*([一二三四五六日天])")
_RE_EN_WEEKDAY = re.compile(
    r"\b(next|this|coming|last)?\s*"
    r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues?|wed|thur?s?|fri|sat|sun)\b"
)


def _error(message: str, hint: str) -> dict:
    return {"status": "error", "error": message, "recovery_hint": hint}


def _infer_year(month: int, day: int, meeting: datetime.date) -> datetime.date:
    """Dates without a year are assumed to be the next occurrence near the meeting."""
    candidate = datetime.date(meeting.year, month, day)
    if candidate < meeting - datetime.timedelta(days=60):
        candidate = datetime.date(meeting.year + 1, month, day)
    return candidate


def _explicit_date(text: str, meeting: datetime.date) -> Optional[datetime.date]:
    if m := _RE_ISO.search(text):
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m := _RE_ZH_DATE.search(text):
        month, day = int(m.group(2)), int(m.group(3))
        if m.group(1):
            return datetime.date(int(m.group(1)), month, day)
        return _infer_year(month, day, meeting)
    if m := _RE_EN_MONTH_DAY.search(text):
        return _infer_year(_EN_MONTHS[m.group(1)[:3]], int(m.group(2)), meeting)
    if m := _RE_EN_DAY_MONTH.search(text):
        return _infer_year(_EN_MONTHS[m.group(2)[:3]], int(m.group(1)), meeting)
    if m := _RE_EN_DAY_ONLY.search(text):
        day = int(m.group(1))
        month, year = meeting.month, meeting.year
        if day < meeting.day:  # "the 3rd" said on the 20th means next month
            month, year = (1, year + 1) if month == 12 else (month + 1, year)
        return datetime.date(year, month, day)
    return None


def _weekday_date(text: str, meeting: datetime.date) -> Optional[tuple[datetime.date, str]]:
    week_start = meeting - datetime.timedelta(days=meeting.weekday())
    modifier, weekday = None, None
    if m := _RE_ZH_WEEKDAY.search(text):
        modifier = {"下下": "next2", "下": "next", "上": "last"}.get(m.group(1) or "", "this" if m.group(1) else None)
        weekday = _ZH_WEEKDAYS[m.group(2)]
    elif m := _RE_EN_WEEKDAY.search(text):
        modifier = {"next": "next", "this": "this", "last": "last"}.get(m.group(1) or "", None)
        weekday = _EN_WEEKDAYS[m.group(2)]
    if weekday is None:
        return None
    if modifier == "next":
        return week_start + datetime.timedelta(days=7 + weekday), "weekday in the next calendar week (Mon-Sun)"
    if modifier == "next2":
        return week_start + datetime.timedelta(days=14 + weekday), "weekday two calendar weeks ahead"
    if modifier == "last":
        return week_start + datetime.timedelta(days=-7 + weekday), "weekday in the previous calendar week"
    if modifier == "this":
        return week_start + datetime.timedelta(days=weekday), "weekday in the meeting's calendar week"
    days_ahead = (weekday - meeting.weekday()) % 7
    return meeting + datetime.timedelta(days=days_ahead), "next occurrence of the weekday on or after the meeting date"


def resolve_relative_date(phrase: str, meeting_date: str) -> dict:
    """Converts a spoken deadline into a calendar date, relative to the meeting date.

    Use this for every deadline in the transcript instead of doing date maths
    yourself. Supports English and Chinese, for example: "today", "tomorrow",
    "明天", "this Friday", "下周三", "周五", "end of this week", "in 3 days",
    "11月25号", "December 16", "Friday the 11th", "月底". When the phrase has
    both a weekday and a date (e.g. "周一 11 月 23 号"), both are checked and
    a conflict is reported if they disagree.

    Args:
      phrase: The deadline wording exactly as spoken, e.g. "下周三" or "by Friday".
      meeting_date: The meeting date in YYYY-MM-DD format. Relative phrases are
        resolved against this date, not against today's date.

    Returns:
      A dict with "status" set to one of:
        - "ok": "date" (YYYY-MM-DD), "weekday", and "interpretation" are set.
        - "ambiguous": the phrase names a period, not a day (e.g. "next week").
          "range_start"/"range_end" are set; keep due_date null and due_date_text.
        - "conflict": weekday and explicit date disagree; "candidates" lists both.
        - "unresolved": no date found; keep the original text in due_date_text.
        - "error": bad input; read "recovery_hint" and call again.
    """
    if not isinstance(phrase, str) or not phrase.strip():
        return _error("phrase is empty", "Pass the deadline wording exactly as spoken, e.g. 'next Friday'.")
    try:
        meeting = datetime.date.fromisoformat(str(meeting_date).strip())
    except ValueError:
        return _error(
            f"meeting_date '{meeting_date}' is not YYYY-MM-DD",
            "Read the meeting date from the transcript header and pass it as YYYY-MM-DD.",
        )

    text = phrase.strip().lower()

    def ok(day: datetime.date, interpretation: str) -> dict:
        return {
            "status": "ok",
            "input": phrase,
            "date": day.isoformat(),
            "weekday": _WEEKDAY_NAMES[day.weekday()],
            "interpretation": interpretation,
        }

    try:
        explicit = _explicit_date(text, meeting)
    except ValueError:
        return _error(f"'{phrase}' contains an impossible calendar date", "Check the day and month, then retry.")
    weekday_hit = _weekday_date(text, meeting)

    if explicit and weekday_hit:
        weekday_day, _ = weekday_hit
        spoken_weekday = weekday_day.weekday()
        if explicit.weekday() != spoken_weekday:
            return {
                "status": "conflict",
                "input": phrase,
                "candidates": [
                    {"date": explicit.isoformat(), "weekday": _WEEKDAY_NAMES[explicit.weekday()], "source": "explicit date"},
                    {"date": weekday_day.isoformat(), "weekday": _WEEKDAY_NAMES[spoken_weekday], "source": "weekday"},
                ],
                "recovery_hint": "The weekday and the date disagree. Use the explicit date, and add an open question asking the owner to confirm.",
            }
        return ok(explicit, "explicit date (weekday matches)")
    if explicit:
        return ok(explicit, "explicit date")
    if weekday_hit:
        return ok(*weekday_hit)

    if re.search(r"\b(today|tonight|eod|end of day)\b|今天|今晚|今日", text):
        return ok(meeting, "same day as the meeting")
    if re.search(r"within the hour|in an hour|一小时内|马上", text):
        return ok(meeting, "same day as the meeting (within the hour)")
    if re.search(r"\btomorrow\b|明天|明日", text):
        return ok(meeting + datetime.timedelta(days=1), "day after the meeting")
    if "后天" in text or "day after tomorrow" in text:
        return ok(meeting + datetime.timedelta(days=2), "two days after the meeting")
    if m := re.search(r"in\s+(\d+)\s+days?|(\d+)\s*天[后後内內]", text):
        days = int(m.group(1) or m.group(2))
        return ok(meeting + datetime.timedelta(days=days), f"{days} days after the meeting")
    if re.search(r"end of (this |the )?week|\beow\b|本周内|这周内|本周结束|这周结束|本周末前|这周末前", text):
        friday = meeting + datetime.timedelta(days=(4 - meeting.weekday()) % 7)
        return ok(friday, "end of the meeting's week = Friday (business convention)")
    if re.search(r"end of (this |the )?month|\beom\b|月底|月末", text):
        last = calendar.monthrange(meeting.year, meeting.month)[1]
        return ok(meeting.replace(day=last), "last calendar day of the meeting's month")
    if re.search(r"next week|下周|下个星期|下星期", text):
        start = meeting - datetime.timedelta(days=meeting.weekday()) + datetime.timedelta(days=7)
        return {
            "status": "ambiguous",
            "input": phrase,
            "range_start": start.isoformat(),
            "range_end": (start + datetime.timedelta(days=4)).isoformat(),
            "recovery_hint": "This is a period, not a day. Set due_date to null, keep due_date_text, and mention the range.",
        }
    return {
        "status": "unresolved",
        "input": phrase,
        "recovery_hint": "No date found. Set due_date to null and keep the original wording in due_date_text.",
    }


def _match_attendee(owner: str, attendees: list[str]) -> Optional[str]:
    """Returns the canonical attendee name for an owner, or None if no match."""
    o = owner.casefold().strip()
    exact = [a for a in attendees if a.casefold().strip() == o]
    if exact:
        return exact[0]
    partial = [
        a for a in attendees
        if o in a.casefold() or a.casefold().split()[0] == o.split()[0]
    ]
    return partial[0] if len(partial) == 1 else None


def _task_key(task: str) -> str:
    return re.sub(r"[\W_]+", "", task.casefold())


def validate_action_items(action_items: list[dict], attendees: list[str]) -> dict:
    """Validates and normalises extracted action items before they are reported.

    Call this once with all action items after dates are resolved. It enforces
    the ActionItem schema, replaces missing or vague owners ("someone", "待定")
    with "TBD", maps short names to full attendee names, and flags owners who
    are not attendees (a sign of a hallucinated owner), missing due dates, and
    duplicate tasks. Fix the reported issues, then pass "items" to
    format_action_register.

    Args:
      action_items: List of objects with keys "task" (required), "owner",
        "due_date" (YYYY-MM-DD or null), "due_date_text", "condition", "evidence".
      attendees: Names of the meeting attendees as written in the transcript
        header. Pass an empty list if the header has no attendee list.

    Returns:
      A dict with "status" ("ok", "needs_review", or "error"), "items" (the
      normalised valid items), "issues" (list of {index, type, message}),
      "rejected" (items that failed the schema, with reasons), and "stats".
    """
    if not isinstance(action_items, list):
        return _error("action_items must be a list", "Pass a JSON list of action item objects.")
    attendees = [str(a).strip() for a in (attendees or []) if str(a).strip()]

    items, issues, rejected, seen = [], [], [], {}
    for index, raw in enumerate(action_items):
        try:
            item = ActionItem.model_validate(raw if isinstance(raw, dict) else {"task": str(raw)})
        except ValidationError as exc:
            rejected.append({
                "index": index,
                "reasons": [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()],
            })
            continue

        owner = (item.owner or "").strip()
        if owner.casefold() in OWNER_PLACEHOLDERS:
            item.owner = "TBD"
            issues.append({"index": index, "type": "missing_owner", "message": f"No clear owner for '{item.task}'. Reported as TBD."})
        elif attendees:
            canonical = _match_attendee(owner, attendees)
            if canonical:
                item.owner = canonical
            else:
                issues.append({
                    "index": index,
                    "type": "owner_not_in_attendees",
                    "message": f"Owner '{owner}' is not in the attendee list. Confirm from the transcript or set TBD.",
                })

        if not item.due_date:
            issues.append({"index": index, "type": "missing_due_date", "message": f"No resolved due date for '{item.task}'."})

        key = _task_key(item.task)
        duplicate_of = next((j for k, j in seen.items() if key and (key in k or k in key)), None)
        if duplicate_of is not None:
            issues.append({"index": index, "type": "possible_duplicate", "message": f"Looks like a duplicate of item {duplicate_of}."})
        seen[key] = index
        items.append(item.model_dump())

    blocking = {"owner_not_in_attendees", "possible_duplicate"}
    status = "error" if rejected and not items else (
        "needs_review" if rejected or any(i["type"] in blocking for i in issues) else "ok"
    )
    result = {
        "status": status,
        "items": items,
        "issues": issues,
        "rejected": rejected,
        "stats": {
            "total": len(action_items),
            "valid": len(items),
            "tbd_owner": sum(1 for i in items if i["owner"] == "TBD"),
            "with_due_date": sum(1 for i in items if i["due_date"]),
        },
    }
    if rejected:
        result["recovery_hint"] = "Fix the rejected items (each needs 'task' with 3+ characters; due_date must be YYYY-MM-DD or null) and call again."
    return result


_LABELS = {
    "en": {
        "title": "Action Register", "actions": "Action items", "task": "Task", "owner": "Owner",
        "due": "Due", "notes": "Condition / notes", "decisions": "Decisions", "risks": "Risks",
        "open": "Open questions & follow-ups", "none": "None recorded.",
        "assign": "Assign an owner for", "no_date": "Confirm a due date for",
    },
    "zh": {
        "title": "会议行动项清单", "actions": "行动项", "task": "任务", "owner": "负责人",
        "due": "截止日期", "notes": "前提条件 / 备注", "decisions": "决策", "risks": "风险",
        "open": "待确认事项", "none": "无。",
        "assign": "需指定负责人：", "no_date": "需确认截止日期：",
    },
}


def _cell(value: Optional[str]) -> str:
    return (value or "").replace("|", "\\|").replace("\n", " ").strip()


def format_action_register(
    meeting_title: str,
    meeting_date: str,
    action_items: list[dict],
    decisions: list[str],
    risks: list[str],
    open_questions: list[str],
    output_format: str = "markdown",
    language: str = "en",
) -> dict:
    """Renders the final action register as a Markdown report or JSON.

    Call this last, with the "items" returned by validate_action_items. It adds
    automatic follow-ups for items with a TBD owner or no due date, so nothing
    unowned is silently dropped.

    Args:
      meeting_title: Meeting name from the transcript header.
      meeting_date: Meeting date in YYYY-MM-DD, or "" if unknown.
      action_items: Validated items from validate_action_items.
      decisions: One sentence per decision made in the meeting.
      risks: One sentence per risk or blocker raised.
      open_questions: Unresolved questions or items waiting for confirmation.
      output_format: "markdown" (default) or "json".
      language: "en" or "zh". Use the main language of the transcript.

    Returns:
      A dict with "status" and "content" (the rendered report as a string).
    """
    labels = _LABELS.get(language, _LABELS["en"])
    items = [i for i in (action_items or []) if isinstance(i, dict)]
    follow_ups = list(open_questions or [])
    for item in items:
        if (item.get("owner") or "TBD") == "TBD":
            follow_ups.append(f"{labels['assign']} {item.get('task', '')}")
        if not item.get("due_date") and not item.get("due_date_text"):
            follow_ups.append(f"{labels['no_date']} {item.get('task', '')}")

    if output_format == "json":
        payload = {
            "meeting_title": meeting_title,
            "meeting_date": meeting_date or None,
            "action_items": items,
            "decisions": list(decisions or []),
            "risks": list(risks or []),
            "open_questions": follow_ups,
        }
        return {"status": "ok", "format": "json", "content": json.dumps(payload, ensure_ascii=False, indent=2)}

    lines = [f"## {labels['title']} — {meeting_title}" + (f" ({meeting_date})" if meeting_date else ""), ""]
    lines += [f"### {labels['actions']}", ""]
    if items:
        lines.append(f"| # | {labels['task']} | {labels['owner']} | {labels['due']} | {labels['notes']} |")
        lines.append("|---|---|---|---|---|")
        for n, item in enumerate(items, 1):
            due = item.get("due_date") or ""
            if item.get("due_date_text") and not due:
                due = f"({item['due_date_text']})"
            notes = "; ".join(x for x in [item.get("condition"), item.get("evidence")] if x)
            lines.append(
                f"| {n} | {_cell(item.get('task'))} | {_cell(item.get('owner') or 'TBD')} | {_cell(due)} | {_cell(notes)} |"
            )
    else:
        lines.append(labels["none"])
    for key, values in (("decisions", decisions), ("risks", risks), ("open", follow_ups)):
        lines += ["", f"### {labels[key]}", ""]
        lines += [f"- {v}" for v in values] if values else [labels["none"]]
    return {"status": "ok", "format": "markdown", "content": "\n".join(lines)}
