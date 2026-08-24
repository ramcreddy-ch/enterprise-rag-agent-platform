.PHONY: install lint typecheck test eval run docker-build fmt ci

install:
	pip install -e ".[dev]"

fmt:
	ruff format src tests evaluation

lint:
	ruff check src tests evaluation

typecheck:
	mypy src

test:
	pytest tests -v --cov=enterprise_rag --cov-report=term-missing

test-acl:
	pytest tests -v -m acl_regression

eval:
	python -m evaluation.run_eval

run:
	uvicorn enterprise_rag.main:app --reload --port 8080 --app-dir src

docker-build:
	docker build -t enterprise-rag-agent-platform:local .

ci: lint typecheck test eval
