VENV := .venv

RUN := uv run
PYTHON := $(RUN) python
TOUCH := $(PYTHON) -c 'import sys; from pathlib import Path; Path(sys.argv[1]).touch()'

uv.lock: pyproject.toml
	uv lock

# Build .venv with deps.
$(VENV): uv.lock
	@echo "==> Installing environment..."
	@uv sync --frozen --all-extras
	@$(TOUCH) $@

# Convenience target to build venv
.PHONY: setup
setup: $(VENV)

.PHONY: check
check: $(VENV)
	@echo "==> Checking uv lock..."
	@uv lock --check
	@echo "==> Linting Python code..."
	@$(RUN) ruff check .
	@echo "==> Checking Python dependencies..."
	@$(RUN) deptry .
	@echo "==> Checking Python imports..."
	@$(RUN) lint-imports
	@echo "==> Type checking Python code..."
	@$(RUN) mypy
	@$(MAKE) --no-print-directory openapi
	@git diff --exit-code openapi.json

.PHONY: openapi
openapi: $(VENV)
	@echo "==> Generating OpenAPI schema..."
	@$(PYTHON) -W error -c 'import json; from pathlib import Path; from tarameteo.api import app; Path("openapi.json").write_text(json.dumps(app.openapi(), indent=2) + "\n", newline="\n")'

.PHONY: test
test: $(VENV)
	@echo "==> Testing Python code..."
	@$(RUN) coverage run -p -m pytest

.PHONY: coverage
coverage: $(VENV)
	@echo "==> Checking coverage..."
	@$(RUN) coverage combine
	@$(RUN) coverage html --skip-covered --skip-empty
	@$(RUN) coverage report

.DEFAULT_GOAL := test
