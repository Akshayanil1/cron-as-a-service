.PHONY: install run worker dev test docker-up docker-down clean

install:
	pip install -r requirements.txt

run:
	python -m app.main

worker:
	python -m app.worker

dev:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

test:
	python -m pytest tests/ -v

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
