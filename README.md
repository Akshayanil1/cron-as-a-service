# Cron-as-a-Service

Centralized Distributed Task Scheduler using Redis Sorted Sets.

Submit tasks to run at specific future times via API. The system stores tasks in Redis using ZADD (Sorted Sets) and a worker polls every second using ZRANGEBYSCORE to execute ready tasks.

## Architecture

```
┌─────────┐     ┌─────────┐     ┌──────────────┐
│  Client  │────▶│  Nginx  │────▶│  FastAPI API  │
└─────────┘     └─────────┘     └──────┬───────┘
                                       │
                                       ▼
                                ┌──────────────┐
                                │    Redis     │
                                │  (ZSET)      │
                                └──────┬───────┘
                                       │
                                       ▼
                                ┌──────────────┐
                                │    Worker    │
                                │  (poll 1s)   │
                                └──────┬───────┘
                                       │
                                       ▼
                                ┌──────────────┐
                                │   Webhook    │
                                │  (POST)      │
                                └──────────────┘
```

## How It Works

1. **API receives task**: `POST /tasks` with a URL and future `run_at` timestamp
2. **Redis ZSET stores it**: Task is stored with score = UNIX timestamp via `ZADD`
3. **Worker polls**: Every second, `ZRANGEBYSCORE` fetches tasks where score <= now
4. **Execution**: Worker pops the task and sends a POST request to the webhook URL
5. **Retry on failure**: Failed tasks are retried with exponential backoff
6. **Dead Letter Queue**: After max retries, tasks go to a Redis List for inspection

## Quick Start

### Docker (Recommended)

```bash
docker compose up -d --build
```

### Manual Setup

```bash
# Install dependencies
pip install -r requirements.txt

# Start Redis
redis-server &

# Start the API
python -m app.main

# Start the worker (in another terminal)
python -m app.worker
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/tasks` | Schedule a new task |
| `GET` | `/tasks` | List all tasks (filter by status) |
| `GET` | `/tasks/{id}` | Get task details |
| `DELETE` | `/tasks/{id}` | Cancel a scheduled task |
| `GET` | `/stats` | Get queue statistics |
| `GET` | `/health` | Health check |

## Usage Examples

### Schedule a Task

```bash
curl -X POST http://localhost:8000/tasks \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/webhook",
    "run_at": "2026-06-18T18:00:00Z",
    "description": "Hit webhook at 6 PM",
    "max_retries": 3
  }'
```

### Schedule with Payload

```bash
curl -X POST http://localhost:8000/tasks \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/api/notify",
    "run_at": "2026-06-19T09:00:00Z",
    "payload": {"message": "Good morning!", "channel": "alerts"},
    "description": "Morning notification"
  }'
```

### List Scheduled Tasks

```bash
curl http://localhost:8000/tasks?limit=10
```

### Check Stats

```bash
curl http://localhost:8000/stats
```

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `REDIS_HOST` | `localhost` | Redis host |
| `REDIS_PORT` | `6379` | Redis port |
| `REDIS_DB` | `0` | Redis database |
| `WORKER_POLL_INTERVAL` | `1` | Worker poll interval (seconds) |
| `MAX_RETRIES` | `3` | Max retries before dead letter |

## Tech Stack

- **FastAPI** - High-performance Python API framework
- **Redis** - Sorted Sets (ZSET) for time-based task storage
- **httpx** - Async HTTP client for webhook execution
- **Docker** - Containerized deployment
- **Nginx** - Reverse proxy and load balancing

## Key Redis Commands

| Command | Purpose |
|---------|---------|
| `ZADD cron:scheduled <timestamp> <task>` | Add task to scheduled queue |
| `ZRANGEBYSCORE cron:scheduled -inf <now>` | Fetch ready tasks |
| `ZREM cron:scheduled <task>` | Remove task after execution |
| `RPUSH cron:dead_letter <task>` | Push failed task to DLQ |
| `SADD cron:executed <task>` | Track completed tasks |

## License

MIT
