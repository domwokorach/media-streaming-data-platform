.PHONY: help dev tv-refresh security js-smoke install test coverage lint run generate process process-docker analytics docker-up docker-down \
	dashboard dashboard-docker infra-validate demo validate-products list-products tvmaze

help:  ## List the available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

install:  ## Install the platform, dashboard and development dependencies
	python -m pip install -e '.[dev,dashboard]'
test:  ## Run the test suite
	python -m pytest
coverage:  ## Run the tests with a coverage report (terminal and coverage.xml)
	python -m pytest --cov --cov-report=term-missing:skip-covered --cov-report=xml
lint:  ## Lint with Ruff
	python -m ruff check .
run:  ## Start the ingestion API on port 8000
	python -m uvicorn services.ingestion.main:app --port 8000
generate:  ## Send 100 synthetic events to the local API
	python event-generator/generate.py --count 100
process:  ## Drain the local inbox into processed events
	python -m pipelines.local_worker
process-docker:  ## Drain the inbox inside the Docker Compose API container
	docker compose exec -T api python -m pipelines.local_worker
analytics:  ## Print analytics from the local store
	python -m scripts.analytics
docker-up:  ## Start the API with Docker Compose
	docker compose up --build -d --wait
docker-down:  ## Stop Docker Compose services
	docker compose -f docker-compose.yml -f compose.dashboard.yml down
dashboard:  ## Start the platform dashboard on http://127.0.0.1:8501
	python -m streamlit run dashboard/app.py --server.address 127.0.0.1 --server.port 8501
dashboard-docker:  ## Start the API and dashboard with Docker Compose
	docker compose -f docker-compose.yml -f compose.dashboard.yml up --build -d --wait
infra-validate:  ## Format-check and validate the platform Terraform and the data product module
	terraform -chdir=infrastructure fmt -check -recursive
	terraform -chdir=infrastructure init -backend=false
	terraform -chdir=infrastructure validate
	terraform -chdir=infrastructure/modules/data-product init -backend=false
	terraform -chdir=infrastructure/modules/data-product validate
demo:  ## Run the API, generator, worker and analytics end to end with a temporary store
	bash scripts/demo.sh
validate-products:  ## Validate every catalogue manifest against the schema and policy
	python -m catalog validate
list-products:  ## List catalogue products and their status
	python -m catalog list
tvmaze:
	python -m pipelines.tvmaze
dev:
	python -m uvicorn services.ingestion.main:app --host 127.0.0.1 --port $(or $(PORT),8000) --reload
tv-refresh:
	python -m services.tv.cli refresh
security:
	python -m pip_audit --skip-editable
	python -m bandit -q -r services pipelines -ll
js-smoke:
	node tests/js/smoke.js http://127.0.0.1:$(or $(PORT),8000)
	node tests/js/charts.test.js
