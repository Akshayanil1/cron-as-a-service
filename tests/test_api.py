import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.redis_client import get_redis
from app.config import SCHEDULED_QUEUE, DEAD_LETTER_QUEUE, EXECUTED_SET

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_redis():
    r = get_redis()
    r.flushdb()
    yield
    r.flushdb()


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_create_task():
    future_time = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    payload = {
        "url": "https://example.com/webhook",
        "run_at": future_time,
        "description": "Test task",
    }
    response = client.post("/tasks", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["task_id"] is not None
    assert data["status"] == "scheduled"
    assert data["url"] == "https://example.com/webhook"


def test_create_task_with_payload():
    future_time = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    payload = {
        "url": "https://example.com/webhook",
        "run_at": future_time,
        "payload": {"key": "value", "number": 42},
        "description": "Task with payload",
    }
    response = client.post("/tasks", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["payload"] == {"key": "value", "number": 42}


def test_create_task_past_time_rejected():
    past_time = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    payload = {
        "url": "https://example.com/webhook",
        "run_at": past_time,
    }
    response = client.post("/tasks", json=payload)
    assert response.status_code == 400


def test_list_tasks_empty():
    response = client.get("/tasks")
    assert response.status_code == 200
    assert response.json() == []


def test_list_tasks():
    future_time = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    client.post(
        "/tasks",
        json={"url": "https://example.com/webhook", "run_at": future_time},
    )
    response = client.get("/tasks")
    assert response.status_code == 200
    assert len(response.json()) == 1


def test_get_task():
    future_time = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    create_resp = client.post(
        "/tasks",
        json={"url": "https://example.com/webhook", "run_at": future_time},
    )
    task_id = create_resp.json()["task_id"]

    response = client.get(f"/tasks/{task_id}")
    assert response.status_code == 200
    assert response.json()["task_id"] == task_id


def test_get_task_not_found():
    response = client.get("/tasks/nonexistent")
    assert response.status_code == 404


def test_cancel_task():
    future_time = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    create_resp = client.post(
        "/tasks",
        json={"url": "https://example.com/webhook", "run_at": future_time},
    )
    task_id = create_resp.json()["task_id"]

    response = client.delete(f"/tasks/{task_id}")
    assert response.status_code == 204

    get_resp = client.get(f"/tasks/{task_id}")
    assert get_resp.status_code == 404


def test_cancel_task_not_found():
    response = client.delete("/tasks/nonexistent")
    assert response.status_code == 404


def test_stats():
    future_time = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    client.post(
        "/tasks",
        json={"url": "https://example.com/webhook", "run_at": future_time},
    )

    response = client.get("/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["scheduled"] == 1
    assert data["total"] == 1


def test_worker_redis_zset():
    r = get_redis()
    future_time = (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat()
    response = client.post(
        "/tasks",
        json={
            "url": "https://httpbin.org/post",
            "run_at": future_time,
            "description": "Worker integration test",
        },
    )
    assert response.status_code == 201

    count = r.zcard(SCHEDULED_QUEUE)
    assert count == 1

    members = r.zrangebyscore(SCHEDULED_QUEUE, "-inf", "+inf", withscores=True)
    assert len(members) == 1
    data = json.loads(members[0][0])
    assert data["url"] == "https://httpbin.org/post"
