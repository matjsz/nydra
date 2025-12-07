SHELL := /bin/bash

.PHONY: help env stack-up stack-down train eval drift features api smoke e2e lint format

help:
	@grep -E '^[a-zA-Z_-]+:.*?#' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?#"}; {printf "%-20s %s\n", $$1, $$2}'

env: ## Copy env example
	cp .env.example .env

stack-up: ## Start local stack
	docker compose --profile dev up --build -d

stack-down: ## Stop local stack
	docker compose --profile dev down

train: ## Run training flow
	uv run python -m src.flows.train run --model_name $${MODEL_NAME:-my_model}

eval: ## Run eval flow
	uv run python -m src.flows.eval run --model_name $${MODEL_NAME:-my_model}

drift: ## Run drift flow
	uv run python -m src.flows.drift run --model_name $${MODEL_NAME:-my_model}

features: ## Run features flow
	uv run python -m src.flows.features run --feature_version $${VERSION:-v1} --push_redis $${PUSH_REDIS:-False}

api: ## Start API locally
	uv run uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000

smoke: ## Run smoke tests
	uv run python scripts/smoke.py

e2e: ## Run end-to-end tests
	uv run python scripts/e2e.py

promote: ## Run eval then promote run_id (use RUN_ID, TO, MODEL_NAME, DELTA)
	uv run python scripts/promotion_guarded.py $${RUN_ID} --to $${TO:-champion} --model_name $${MODEL_NAME:-{{ cookiecutter.model_name }}} --min_auc_delta $${AUC_DELTA:-0.0} --min_acc_delta $${ACC_DELTA:-0.0} --dataset_path $${DATASET_PATH}

db-upgrade: ## Run alembic migrations
	uv run python scripts/db_upgrade.py

lint: ## Lint
	uv run ruff check .

format: ## Format
	uv run ruff format .
