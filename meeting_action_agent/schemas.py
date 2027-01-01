"""Pydantic schemas that define the contract for extracted meeting artifacts.

The LLM proposes items; these schemas decide what is structurally valid.
Keeping the contract in code (not only in the prompt) makes the output
predictable and testable.
"""

import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Owner values that mean "nobody was assigned". They are normalised to "TBD"
# so the agent never silently invents an owner.
OWNER_PLACEHOLDERS = {
    "",
    "tbd",
    "tba",
    "none",
    "null",
    "n/a",
    "na",
    "unknown",
    "unassigned",
    "someone",
    "somebody",
    "anyone",
    "team",
    "待定",
    "未定",
    "待确认",
    "无",
    "未知",
    "某人",
}


class ActionItem(BaseModel):
    """A single follow-up task agreed in the meeting."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    task: str = Field(min_length=3, max_length=300, description="What needs to be done.")
    owner: Optional[str] = Field(
        default=None,
        max_length=80,
        description="Person accountable. Use null if nobody was clearly assigned.",
    )
    due_date: Optional[str] = Field(
        default=None, description="Resolved due date in YYYY-MM-DD, or null."
    )
    due_date_text: Optional[str] = Field(
        default=None,
        max_length=120,
        description="Original wording of the deadline, e.g. '下周三' or 'end of this week'.",
    )
    condition: Optional[str] = Field(
        default=None,
        max_length=300,
        description="Pre-condition, e.g. 'only if the reconciliation passes'.",
    )
    evidence: Optional[str] = Field(
        default=None,
        max_length=400,
        description="Short quote or timestamp from the transcript that supports the item.",
    )

    @field_validator("due_date")
    @classmethod
    def _iso_date(cls, value: Optional[str]) -> Optional[str]:
        if value in (None, ""):
            return None
        try:
            datetime.date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(
                f"due_date '{value}' is not YYYY-MM-DD; resolve it with "
                "resolve_relative_date or set it to null and keep due_date_text."
            ) from exc
        return value


class MeetingRegister(BaseModel):
    """Everything the agent returns for one meeting."""

    model_config = ConfigDict(extra="ignore")

    meeting_title: str = Field(min_length=1, max_length=200)
    meeting_date: Optional[str] = None
    action_items: list[ActionItem] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
