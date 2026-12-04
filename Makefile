.PHONY: help dev monitoring build down test lint format seed clean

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
	pytest --cov=app --cov-report=term-missing

lint:
	flake8 app
	isort --check-only app
	mypy app

format:
	black app
	isort app

seed:
	python -m app.shared.seed

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache .coverage htmlcov .mypy_cache
