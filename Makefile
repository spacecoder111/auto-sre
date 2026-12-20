.PHONY: up down logs build build-sandbox test test-java test-python benchmark clean

COMPOSE ?= docker compose

build-sandbox:
	docker build -t auto-sre-sandbox:latest -f ai-worker/sandbox.Dockerfile ai-worker

build:
	cd control-plane && mvn -B test-compile
	python -m compileall -q ai-worker/app demo-target-app/app evals

up: build-sandbox
	$(COMPOSE) up --build -d
	@echo "Auto-SRE stack started:"
	@echo "  Control Plane : http://localhost:8080"
	@echo "  AI Worker     : http://localhost:8000"
	@echo "  Demo Target   : http://localhost:8001"

down:
	$(COMPOSE) down --remove-orphans

logs:
	$(COMPOSE) logs -f --tail=100

test-java:
	cd control-plane && mvn -B test

test-python:
	cd ai-worker && python -m pytest -v tests
	cd demo-target-app && python -m pytest -v tests

test: test-java test-python

benchmark:
	python evals/run_benchmark.py \
		--demo-url http://localhost:8001 \
		--control-plane-url http://localhost:8080 \
		--repo-path demo-target-app \
		--output BENCHMARKS.md

clean:
	cd control-plane && mvn -B clean
	rm -rf .pytest_cache ai-worker/.pytest_cache demo-target-app/.pytest_cache .auto-sre-workspaces
