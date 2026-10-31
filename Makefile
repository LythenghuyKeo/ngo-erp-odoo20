.DEFAULT_GOAL := help
SHELL := /bin/bash

COMPOSE ?= docker compose
PYTHON ?= python3
RUFF ?= ruff
DB ?= ngo_dev
TEST_DB ?= ngo_test

.PHONY: help setup compose-check build up start tools down ps logs restart upgrade test test-update lint format format-check validate quality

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

upgrade: ## Safely upgrade ngo_grants in DB (default: ngo_dev)
	@set -e; \
	$(COMPOSE) stop odoo; \
	trap '$(COMPOSE) up -d odoo' EXIT; \
	$(COMPOSE) run --rm odoo odoo -d $(DB) -u ngo_grants --stop-after-init

test: ## Install ngo_grants and run Odoo tests in TEST_DB (default: ngo_test)
	$(COMPOSE) run --rm odoo odoo -d $(TEST_DB) -i ngo_grants --test-tags /ngo_grants --stop-after-init --without-demo

test-update: ## Update ngo_grants and rerun Odoo tests in an existing TEST_DB
	$(COMPOSE) run --rm odoo odoo -d $(TEST_DB) -u ngo_grants --test-tags /ngo_grants --stop-after-init --without-demo

lint: ## Run Ruff lint checks
	$(RUFF) check addons scripts

format: ## Format Python files with Ruff
	$(RUFF) format addons scripts

format-check: ## Check Ruff formatting without changing files
	$(RUFF) format --check addons scripts

validate: ## Validate addon metadata and compile Python sources
	$(PYTHON) scripts/validate_repo.py
	$(PYTHON) -m compileall -q addons scripts

quality: lint format-check validate ## Run local lint, formatting, and repository checks
