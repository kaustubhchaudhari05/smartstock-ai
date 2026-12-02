from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class TaskHealth(BaseModel):
    task: str
    schedule_minutes: int | None = Field(description="Beat interval; null for tasks queued by other tasks")
    last_status: Literal["success", "skipped", "retrying", "failure"] | None
    last_run_at: datetime | None
    last_success_at: datetime | None
    last_failure_at: datetime | None
    last_error: str | None = Field(description="Exception class name only")
    overdue: bool | None = Field(description="Scheduled task without a success for over 2 intervals; null if it never ran")


class TasksHealth(BaseModel):
    status: Literal["ok", "degraded", "unknown"] = Field(
        description="degraded: a task is overdue or its last run failed; unknown: a scheduled task never ran yet"
    )
    tasks: list[TaskHealth]
