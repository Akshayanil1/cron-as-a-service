from pydantic import BaseModel, HttpUrl, Field
from typing import Optional
from datetime import datetime
from enum import Enum


class TaskStatus(str, Enum):
    SCHEDULED = "scheduled"
    EXECUTED = "executed"
    FAILED = "failed"


class TaskCreate(BaseModel):
    url: HttpUrl
    payload: Optional[dict] = None
    run_at: datetime
    description: Optional[str] = None
    max_retries: int = Field(default=3, ge=0, le=10)


class TaskResponse(BaseModel):
    task_id: str
    url: str
    payload: Optional[dict] = None
    run_at: datetime
    run_at_timestamp: float
    description: Optional[str] = None
    status: TaskStatus
    retry_count: int = 0


class DeadLetterTask(BaseModel):
    task_id: str
    url: str
    payload: Optional[dict] = None
    run_at: float
    description: Optional[str] = None
    error: str
    retry_count: int
    failed_at: float
