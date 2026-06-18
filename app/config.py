import os
from dotenv import load_dotenv

load_dotenv()

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_DB = int(os.getenv("REDIS_DB", 0))
WORKER_POLL_INTERVAL = int(os.getenv("WORKER_POLL_INTERVAL", 1))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", 3))

SCHEDULED_QUEUE = "cron:scheduled"
DEAD_LETTER_QUEUE = "cron:dead_letter"
EXECUTED_SET = "cron:executed"
