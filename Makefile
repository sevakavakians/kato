.PHONY: help install install-dev run lint format security dead-code quality \
	test test-integration test-api test-all test-cov clean clean-venv pre-commit \
	docker-build docker-up docker-down docker-restart docker-logs

# KATO runs only in Docker. Tests run from a Python 3.10 venv on the host
# against the isolated live-test stack (tests/livestack/stack.sh). STACK=up
# builds the working tree, starts the stack and tears it down afterwards;
# STACK=reuse runs against a stack that is already up.
STACK ?= up

# The paths CI lints (.github/workflows/ci.yml).
LINT_PATHS = kato/ tests/ benchmarks/ scripts/ examples/

help: ## Show this help message
	@echo 'Usage: make [target]'
	@echo ''
	@echo 'Available targets:'
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  %-20s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Install the pinned runtime dependencies into the active venv
	pip install -r requirements.lock

install-dev: ## Install runtime, test and development tools into the active venv
	pip install -r requirements-dev.txt
	pre-commit install

run: ## Start KATO and its stores in Docker
	./start.sh start

lint: ## Run the linter on the paths CI checks
	ruff check $(LINT_PATHS)

format: ## Apply ruff's lint autofixes (the codebase is not ruff-formatted)
	ruff check --fix $(LINT_PATHS)

security: ## Run security checks (bandit)
	bandit -r kato/ -c pyproject.toml

dead-code: ## Find unused code (vulture)
	vulture kato/ --min-confidence 80

quality: lint security ## Run all code quality checks
	@echo "✅ All quality checks passed!"

test: ## Run unit tests on the live-test stack (STACK=up|reuse)
	./run_tests.sh --stack $(STACK) tests/tests/unit/

test-integration: ## Run integration tests on the live-test stack
	./run_tests.sh --stack $(STACK) tests/tests/integration/

test-api: ## Run API tests on the live-test stack
	./run_tests.sh --stack $(STACK) tests/tests/api/

test-all: ## Run all tests on the live-test stack
	./run_tests.sh --stack $(STACK) tests/tests/

test-cov: ## Run all tests with a coverage report of the in-process code
	./run_tests.sh --stack $(STACK) tests/tests/ --cov=kato --cov-report=term-missing --cov-report=html

clean: ## Remove generated files (caches, coverage, build metadata)
	find . \( -path ./venv -o -path ./.git \) -prune -o -type d -name "__pycache__" -prune -exec rm -rf {} +
	find . \( -path ./venv -o -path ./.git \) -prune -o -type f -name "*.py[co]" -exec rm -f {} +
	find . \( -path ./venv -o -path ./.git \) -prune -o -type d -name "*.egg-info" -prune -exec rm -rf {} +
	rm -rf .pytest_cache tests/.pytest_cache .ruff_cache htmlcov .coverage

clean-venv: ## Remove the test venv (./run_tests.sh recreates it with python3.10)
	rm -rf venv

pre-commit: ## Run pre-commit hooks on all files
	pre-commit run --all-files

docker-build: ## Build Docker image (no cache)
	docker compose build --no-cache

docker-up: ## Start Docker services
	./start.sh start

docker-down: ## Stop Docker services
	docker compose down

docker-restart: ## Restart Docker services
	docker compose restart

docker-logs: ## View Docker logs
	docker compose logs -f kato
