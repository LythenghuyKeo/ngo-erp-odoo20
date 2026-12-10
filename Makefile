.DEFAULT_GOAL := help
SHELL := /bin/bash

COMPOSE ?= docker compose
PYTHON ?= python3
RUFF ?= ruff
DB ?= ngo_dev
TEST_DB ?= ngo_test
BASE ?= origin/main
ADDONS ?= ngo_grants,ngo_projects,ngo_expenses
TEST_TAGS ?= /ngo_grants,/ngo_projects,/ngo_expenses

.PHONY: help setup compose-check build up start tools down ps logs restart upgrade test test-update lint format format-check validate devlog docs-check reconciliation-check quality

help: ## Show available project commands
	@awk 'BEGIN { FS = ":.*## " } /^[a-zA-Z_-]+:.*## / { printf "  make %-16s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

setup: ## Create .env from .env.example without overwriting an existing .env
	@if [ -f .env ]; then \
		echo ".env already exists; leaving it unchanged."; \
	else \
		cp .env.example .env && echo "Created .env. Edit its passwords before starting Docker."; \
	fi

compose-check: ## Validate the Compose configuration
	$(COMPOSE) config --quiet

build: ## Build the Odoo image
	$(COMPOSE) build odoo

up: ## Build and start Odoo, PostgreSQL, and Adminer
	$(COMPOSE) --profile tools up -d --build

start: ## Start Odoo and PostgreSQL without Adminer
	$(COMPOSE) up -d

tools: ## Start Odoo, PostgreSQL, and Adminer
	$(COMPOSE) --profile tools up -d

down: ## Stop and remove containers while preserving named data volumes
	$(COMPOSE) --profile tools down

ps: ## Show service status
	$(COMPOSE) --profile tools ps

logs: ## Follow recent Odoo logs
	$(COMPOSE) logs -f --tail=100 odoo

restart: ## Restart Odoo after Python-only changes
	$(COMPOSE) restart odoo

upgrade: ## Safely upgrade NGO addons in DB (default: ngo_dev)
	@set -e; \
	$(COMPOSE) stop odoo; \
	trap '$(COMPOSE) up -d odoo' EXIT; \
	$(COMPOSE) run --rm odoo odoo -d $(DB) -u $(ADDONS) --stop-after-init

test: ## Install NGO addons and run Odoo tests in TEST_DB (default: ngo_test)
	$(COMPOSE) run --rm odoo odoo -d $(TEST_DB) -i $(ADDONS) --test-tags $(TEST_TAGS) --stop-after-init --without-demo

test-update: ## Update NGO addons and rerun Odoo tests in an existing TEST_DB
	$(COMPOSE) run --rm odoo odoo -d $(TEST_DB) -u $(ADDONS) --test-tags $(TEST_TAGS) --stop-after-init --without-demo

lint: ## Run Ruff lint checks
	$(RUFF) check addons scripts

format: ## Format Python files with Ruff
	$(RUFF) format addons scripts

format-check: ## Check Ruff formatting without changing files
	$(RUFF) format --check addons scripts

validate: ## Validate addon metadata and compile Python sources
	$(PYTHON) scripts/validate_repo.py
	$(PYTHON) -m compileall -q addons scripts

devlog: ## Create/refresh today's daily log from Git (DATE=YYYY-MM-DD for another day)
	$(PYTHON) scripts/devlog.py $(if $(DATE),--date $(DATE))

docs-check: ## Fail if daily logs/task records drift from the real change (BASE=origin/main)
	$(PYTHON) scripts/check_docs.py --base $(BASE)

reconciliation-check: ## Validate NGO-16 sample and run standalone financial regressions
	$(PYTHON) scripts/verify_ngo16_reconciliation.py
	$(PYTHON) -m unittest discover -s scripts/tests -p 'test_ngo16_reconciliation.py' -v

quality: lint format-check validate reconciliation-check docs-check ## Run local lint, formatting, repository, reconciliation, and docs checks
