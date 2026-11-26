.DEFAULT_GOAL := help
.PHONY: help verify lint test fmt sync hooks

help: ## Show the targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  %-8s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

verify: ## Run every check: the definition of green
	scripts/verify.sh

lint: ## Run the static checks: lint, types, shell scripts, workflows
	scripts/verify.sh lint types shell workflows

test: ## Run the tests, the specification check and the spikes
	scripts/verify.sh tests spec spikes

fmt: ## Rewrite code, JSON and YAML into their canonical form
	cd tools && uv run --locked ruff format .
	cd tools && uv run --locked ruff check --fix .
	cd tools && uv run --locked pgspec fmt

sync: ## Install the locked tools environment
	cd tools && uv sync --locked

hooks: ## Install the git hooks
	uv run --project tools --locked pre-commit install
