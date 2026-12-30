# Run `make` to see what each command does.
.DEFAULT_GOAL := help
.PHONY: help setup db run telegram site test e2e lint check vectors packages live-db answers sync

help:     ## List the commands
	@grep -E '^[a-z-]+: .*##' $(MAKEFILE_LIST) | sed 's/: .*##/\t/' | expand -t 12

setup:    ## Install the packages, load the saved vectors, create .env
	cd api && uv sync && uv run python ../demo/vectors.py load
	cd web && pnpm install && pnpm exec playwright install chromium
	cp -n .env.example .env || true

db:       ## Start the local Postgres
	docker compose up -d --wait

run: db   ## Start the service on http://127.0.0.1:8010
	cd api && uv run --env-file ../.env uvicorn bot.app:app --port 8010

telegram: db ## Answer on Telegram from this machine, for testing (stop with Ctrl+C)
	cd api && uv run python scripts/telegram.py poll

site:     ## Start the website on http://localhost:3010 (needs `make run` in another terminal)
	cd web && pnpm build && pnpm start

test: db  ## Run the tests (needs Postgres, uses no AI)
	api/tests/run.sh
	cd web && pnpm test

e2e: db   ## Click through the website in a real browser, with a stand-in for the AI
	cd web && API_ORIGIN=http://127.0.0.1:8020 NEXT_PUBLIC_TELEGRAM_URL=https://t.me/example_bot NEXT_PUBLIC_TURNSTILE_SITE_KEY=stand-in pnpm build && pnpm test:e2e

lint:     ## Check the code style
	cd api && uv run ruff check .
	cd web && pnpm lint && pnpm typecheck

check: db ## Ask the questions with limits for real (12 free AI requests, 2 minutes)
	cd api && uv run python scripts/check_answers.py limits-v2 && uv run python scripts/check_answers.py limits-v3

vectors:  ## Remake the search vectors at Cloudflare, after changing a document or question
	cd api && uv run --env-file ../.env python ../demo/vectors.py

packages: ## Rewrite the package list Vercel installs, after changing pyproject.toml
	cd api && uv export --no-dev --no-hashes --no-editable --format requirements-txt -o requirements.txt

live-db: ## Prepare the live database. ADMIN=file.env holds the administrator's DATABASE_URL
	cd api && uv run python scripts/live_db.py $(abspath $(ADMIN))

answers:  ## Save answers to the suggested questions again, after a change to the prompt or documents
	cd api && uv run python scripts/save_answers.py

sync: db  ## Read the Google Drive folder now (docs/google-drive.md)
	cd api && uv run --env-file ../.env python scripts/sync_drive.py
