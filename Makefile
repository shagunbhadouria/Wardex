.PHONY: help dev monitoring build down test lint format seed clean smoke-incident guard-demo

help:
	@echo "SentinelAI Developer Commands:"
	@echo "  make dev          Start 4 core services (api, worker, postgres, redis)"
	@echo "  make monitoring   Start Prometheus and Grafana stack"
	@echo "  make build        Build Docker images"
	@echo "  make down         Stop all Docker Compose services"
	@echo "  make test         Run pytest test suite"
	@echo "  make lint         Run flake8, isort, and mypy checks"
	@echo "  make format       Auto-format code with black and isort"
	@echo "  make seed         Seed database with demo dataset"
	@echo "  make clean        Remove cache, build, and bytecode artifacts"
	@echo ""
	@echo "  make train-models Train Isolation Forest + XGBoost on synthetic data"
	@echo "  make train-models-docker Same, inside the api container (docker compose)"
	@echo "  make smoke-incident End-to-end incident analysis against a REAL LLM key"
	@echo "  make guard-demo   Offline Correlation Guard rejection demo (synthetic evidence)"

# Phase 7: verifies a real LLM provider (model ids, JSON, Guard rejections)
# against a running API + worker. Requires a real LLM_API_KEY and
# `make dev` running in another terminal.
smoke-incident:
	python scripts/smoke_incident_analysis.py

guard-demo:
	docker compose run --rm --no-deps sentinelai-api python scripts/demo_guard_rejection.py

train-models:
	python scripts/train_isolation_forest.py
	python scripts/train_xgboost.py

# docker-compose bind-mounts the repo over /app, which hides the models
# trained into the image. Training through the container writes into the
# mounted ./models, so both api and worker see the artifacts.
train-models-docker:
	docker compose run --rm sentinelai-api python scripts/train_isolation_forest.py
	docker compose run --rm sentinelai-api python scripts/train_xgboost.py

dev:
	docker compose up

monitoring:
	python3 grafana/render_datasources.py
	docker compose -f docker-compose.monitoring.yml up -d

render-datasources:
	python3 grafana/render_datasources.py

build:
	docker compose build

down:
	docker compose down
	docker compose -f docker-compose.monitoring.yml down

test:
	docker build --target test -t wardex-test .
	docker run --rm --network sentinelai-network -v "$(PWD)":/app -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/sentinelai -e REDIS_URL=redis://redis:6379/0 wardex-test pytest app/ --no-cov -o addopts=''

test-docker:
	docker build --target test -t wardex-test .
	docker run --rm --network sentinelai-network -v "$(PWD)":/app -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/sentinelai -e REDIS_URL=redis://redis:6379/0 wardex-test pytest app/ --no-cov -o addopts=''

lint-docker:
	docker run --rm --network sentinelai-network -v "$(PWD)":/app wardex-test sh -c "flake8 app && isort --check-only app && mypy app"

lint:
	docker build --target test -t wardex-test .
	docker run --rm --network sentinelai-network -v "$(PWD)":/app wardex-test sh -c "flake8 app && isort --check-only app && mypy app"

format:
	black app
	isort app

seed:
	python -m app.shared.seed

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache .coverage htmlcov .mypy_cache
