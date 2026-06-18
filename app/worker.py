import json
import time
import logging
from datetime import datetime, timezone

import httpx

from app.redis_client import get_redis
from app.config import SCHEDULED_QUEUE, DEAD_LETTER_QUEUE, EXECUTED_SET, WORKER_POLL_INTERVAL, MAX_RETRIES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def execute_task(task_data: dict) -> bool:
    url = task_data["url"]
    payload = json.loads(task_data["payload"]) if task_data["payload"] else None

    try:
        with httpx.Client(timeout=30.0) as client:
            if payload:
                response = client.post(url, json=payload)
            else:
                response = client.post(url)

            if response.status_code >= 400:
                logger.error(f"Task {task_data['task_id']} failed with status {response.status_code}")
                return False

            logger.info(
                f"Task {task_data['task_id']} executed successfully "
                f"(status={response.status_code})"
            )
            return True

    except httpx.RequestError as e:
        logger.error(f"Task {task_data['task_id']} request failed: {e}")
        return False
    except Exception as e:
        logger.error(f"Task {task_data['task_id']} unexpected error: {e}")
        return False


def push_to_dead_letter(task_data: dict, error: str):
    r = get_redis()
    task_data["error"] = error
    task_data["failed_at"] = datetime.now(timezone.utc).timestamp()
    task_data["status"] = "failed"
    r.rpush(DEAD_LETTER_QUEUE, json.dumps(task_data))
    logger.warning(f"Task {task_data['task_id']} moved to dead letter queue: {error}")


def move_to_executed(task_data: dict):
    r = get_redis()
    task_data["status"] = "executed"
    r.zadd(EXECUTED_SET, {json.dumps(task_data): task_data["run_at"]})


def poll_and_execute():
    r = get_redis()
    logger.info("Worker started. Polling Redis every %d second(s)...", WORKER_POLL_INTERVAL)

    while True:
        now = datetime.now(timezone.utc).timestamp()

        ready_tasks = r.zrangebyscore(SCHEDULED_QUEUE, "-inf", now, withscores=True)

        if ready_tasks:
            logger.info(f"Found {len(ready_tasks)} ready task(s)")

        for member, score in ready_tasks:
            task_data = json.loads(member)

            removed = r.zrem(SCHEDULED_QUEUE, member)
            if not removed:
                continue

            logger.info(f"Executing task {task_data['task_id']} (scheduled for {score})")

            success = execute_task(task_data)

            if success:
                move_to_executed(task_data)
            else:
                retry_count = task_data.get("retry_count", 0) + 1
                max_retries = task_data.get("max_retries", MAX_RETRIES)

                if retry_count < max_retries:
                    task_data["retry_count"] = retry_count
                    retry_delay = min(60 * (2 ** (retry_count - 1)), 300)
                    retry_at = now + retry_delay
                    task_data["run_at"] = retry_at
                    r.zadd(SCHEDULED_QUEUE, {json.dumps(task_data): retry_at})
                    logger.info(
                        f"Task {task_data['task_id']} rescheduled for retry {retry_count}/{max_retries} "
                        f"in {retry_delay}s"
                    )
                else:
                    push_to_dead_letter(task_data, f"Failed after {max_retries} retries")

        time.sleep(WORKER_POLL_INTERVAL)


if __name__ == "__main__":
    poll_and_execute()
