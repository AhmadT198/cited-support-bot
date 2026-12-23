# Run `make` to see what each command does.
.DEFAULT_GOAL := help
.PHONY: help setup db run test lint check vectors

help:     ## List the commands
	@grep -E '^[a-z]+: .*##' $(MAKEFILE_LIST) | sed 's/: .*##/\t/' | expand -t 12

setup:    ## Install the packages, load the saved vectors, create .env
	cd api && uv sync && uv run python ../demo/vectors.py import
	cp -n .env.example .env || true

db:       ## Start the local Postgres
	docker compose up -d --wait

run: db   ## Start the service on http://127.0.0.1:8010
	cd api && uv run --env-file ../.env uvicorn bot.app:app --port 8010

test: db  ## Run the tests (needs Postgres, uses no AI)
	cd api && uv run pytest -q

lint:     ## Check the code style
	cd api && uv run ruff check .

check: db ## Ask the tuning questions for real (uses the free AI quota, 2 to 3 minutes)
	cd api && uv run python scripts/check_answers.py tune
	cd api && uv run python scripts/check_answers.py apply-tune

vectors:  ## Remake the search vectors on Colab, after changing a document or question
	demo/vectors.sh
