import uuid
import json
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query

from app.models import TaskCreate, TaskResponse, TaskStatus, DeadLetterTask
from app.redis_client import get_redis
from app.config import SCHEDULED_QUEUE, DEAD_LETTER_QUEUE, EXECUTED_SET, MAX_RETRIES

app = FastAPI(
    title="Cron-as-a-Service",
    description="Centralized Distributed Task Scheduler using Redis Sorted Sets",
    version="1.0.0",
)


@app.post("/tasks", response_model=TaskResponse, status_code=201)
def create_task(task: TaskCreate):
    r = get_redis()
    task_id = str(uuid.uuid4())
    run_at_ts = task.run_at.replace(tzinfo=timezone.utc).timestamp()

    if run_at_ts < datetime.now(timezone.utc).timestamp():
        raise HTTPException(
            status_code=400,
            detail="run_at must be a future timestamp",
        )

    task_data = {
        "task_id": task_id,
        "url": str(task.url),
        "payload": json.dumps(task.payload) if task.payload else None,
        "run_at": run_at_ts,
        "description": task.description or "",
        "status": TaskStatus.SCHEDULED.value,
        "retry_count": 0,
        "max_retries": task.max_retries,
    }

    r.zadd(SCHEDULED_QUEUE, {json.dumps(task_data): run_at_ts})

    return TaskResponse(
        task_id=task_id,
        url=str(task.url),
        payload=task.payload,
        run_at=task.run_at,
        run_at_timestamp=run_at_ts,
        description=task.description,
        status=TaskStatus.SCHEDULED,
        retry_count=0,
    )


@app.get("/tasks", response_model=List[TaskResponse])
def list_tasks(
    status: Optional[TaskStatus] = Query(None, description="Filter by status"),
    limit: int = Query(50, ge=1, le=500),
):
    r = get_redis()
    tasks = []

    if status == TaskStatus.SCHEDULED or status is None:
        raw = r.zrangebyscore(SCHEDULED_QUEUE, "-inf", "+inf", withscores=True)
        for member, score in raw:
            data = json.loads(member)
            tasks.append(
                TaskResponse(
                    task_id=data["task_id"],
                    url=data["url"],
                    payload=json.loads(data["payload"]) if data["payload"] else None,
                    run_at=datetime.fromtimestamp(data["run_at"], tz=timezone.utc),
                    run_at_timestamp=data["run_at"],
                    description=data.get("description"),
                    status=TaskStatus(data["status"]),
                    retry_count=data.get("retry_count", 0),
                )
            )

    if status == TaskStatus.FAILED or status is None:
        raw_dl = r.lrange(DEAD_LETTER_QUEUE, 0, -1)
        for member in raw_dl:
            data = json.loads(member)
            tasks.append(
                TaskResponse(
                    task_id=data["task_id"],
                    url=data["url"],
                    payload=json.loads(data["payload"]) if data["payload"] else None,
                    run_at=datetime.fromtimestamp(data["run_at"], tz=timezone.utc),
                    run_at_timestamp=data["run_at"],
                    description=data.get("description"),
                    status=TaskStatus.FAILED,
                    retry_count=data.get("retry_count", 0),
                )
            )

    if status == TaskStatus.EXECUTED:
        raw_exec = r.zrangebyscore(EXECUTED_SET, "-inf", "+inf", withscores=True)
        for member, score in raw_exec:
            data = json.loads(member)
            tasks.append(
                TaskResponse(
                    task_id=data["task_id"],
                    url=data["url"],
                    payload=json.loads(data["payload"]) if data["payload"] else None,
                    run_at=datetime.fromtimestamp(data["run_at"], tz=timezone.utc),
                    run_at_timestamp=data["run_at"],
                    description=data.get("description"),
                    status=TaskStatus.EXECUTED,
                    retry_count=data.get("retry_count", 0),
                )
            )

    tasks.sort(key=lambda t: t.run_at_timestamp)
    return tasks[:limit]


@app.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: str):
    r = get_redis()

    raw = r.zrangebyscore(SCHEDULED_QUEUE, "-inf", "+inf", withscores=True)
    for member, score in raw:
        data = json.loads(member)
        if data["task_id"] == task_id:
            return TaskResponse(
                task_id=data["task_id"],
                url=data["url"],
                payload=json.loads(data["payload"]) if data["payload"] else None,
                run_at=datetime.fromtimestamp(data["run_at"], tz=timezone.utc),
                run_at_timestamp=data["run_at"],
                description=data.get("description"),
                status=TaskStatus(data["status"]),
                retry_count=data.get("retry_count", 0),
            )

    raw_dl = r.lrange(DEAD_LETTER_QUEUE, 0, -1)
    for member in raw_dl:
        data = json.loads(member)
        if data["task_id"] == task_id:
            return TaskResponse(
                task_id=data["task_id"],
                url=data["url"],
                payload=json.loads(data["payload"]) if data["payload"] else None,
                run_at=datetime.fromtimestamp(data["run_at"], tz=timezone.utc),
                run_at_timestamp=data["run_at"],
                description=data.get("description"),
                status=TaskStatus.FAILED,
                retry_count=data.get("retry_count", 0),
            )

    raw_exec = r.zrangebyscore(EXECUTED_SET, "-inf", "+inf", withscores=True)
    for member, score in raw_exec:
        data = json.loads(member)
        if data["task_id"] == task_id:
            return TaskResponse(
                task_id=data["task_id"],
                url=data["url"],
                payload=json.loads(data["payload"]) if data["payload"] else None,
                run_at=datetime.fromtimestamp(data["run_at"], tz=timezone.utc),
                run_at_timestamp=data["run_at"],
                description=data.get("description"),
                status=TaskStatus.EXECUTED,
                retry_count=data.get("retry_count", 0),
            )

    raise HTTPException(status_code=404, detail="Task not found")


@app.delete("/tasks/{task_id}", status_code=204)
def cancel_task(task_id: str):
    r = get_redis()

    raw = r.zrangebyscore(SCHEDULED_QUEUE, "-inf", "+inf", withscores=True)
    for member, score in raw:
        data = json.loads(member)
        if data["task_id"] == task_id:
            r.zrem(SCHEDULED_QUEUE, member)
            return

    raise HTTPException(status_code=404, detail="Task not found or already executed")


@app.get("/stats")
def get_stats():
    r = get_redis()
    scheduled = r.zcard(SCHEDULED_QUEUE)
    dead_letter = r.llen(DEAD_LETTER_QUEUE)
    executed = r.zcard(EXECUTED_SET)
    return {
        "scheduled": scheduled,
        "executed": executed,
        "dead_letter": dead_letter,
        "total": scheduled + executed + dead_letter,
    }
