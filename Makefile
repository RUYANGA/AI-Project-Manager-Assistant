# Developer shortcuts. Run `make help` to list them.
PY ?= .venv/bin/python

.PHONY: help install install-hooks format lint typecheck test cov check run clean

help:  ## Show this help
	@grep -E "^[a-zA-Z_-]+:.*?## " $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install:  ## Install app and dev dependencies into .venv
	$(PY) -m pip install -r requirements-dev.txt

install-hooks:  ## Install the git pre-commit and pre-push hooks
	$(PY) -m pre_commit install

format:  ## Auto-format and auto-fix code
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .

lint:  ## Lint (flake8 rules, isort, bandit, ...) and check formatting
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

typecheck:  ## Static type checking with mypy (strict)
	$(PY) -m mypy src scripts tests

test:  ## Run the test suite
	$(PY) -m pytest

cov:  ## Run tests with a coverage report
	$(PY) -m pytest --cov --cov-report=term-missing

check:  ## Run every pre-commit hook on all files (what CI should run)
	$(PY) -m pre_commit run --all-files

run:  ## Start the API with auto-reload
	$(PY) -m uvicorn src.main:app --reload

clean:  ## Remove caches
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage
	find . -name __pycache__ -type d -prune -not -path "./.venv/*" -exec rm -rf {} +
