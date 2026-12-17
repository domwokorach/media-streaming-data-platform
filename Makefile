.PHONY: dev tv-refresh security js-smoke install test lint run generate process process-docker analytics docker-up docker-down infra-validate demo validate-products tvmaze
install:
	python -m pip install -e '.[dev]'
test:
	python -m pytest
lint:
	python -m ruff check .
run:
	python -m uvicorn services.ingestion.main:app --port 8000
generate:
	python event-generator/generate.py --count 100
process:
	python -m pipelines.local_worker
process-docker:
	docker compose exec -T api python -m pipelines.local_worker
analytics:
	python -m scripts.analytics
docker-up:
	docker compose up --build -d --wait
docker-down:
	docker compose down
infra-validate:
	terraform -chdir=infrastructure init -backend=false
	terraform -chdir=infrastructure validate
demo:
	bash scripts/demo.sh
validate-products:
	python -m catalog.validate product.yaml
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
