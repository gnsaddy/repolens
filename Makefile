.PHONY: eval-bugs sample e2e help changelog changelog-index eval eval-baseline run stop dev-api dev-web test test-api test-web test-pg lint fmt typecheck build migrate up down logs clean check
.DEFAULT_GOAL := help

VENV = cd backend && . .venv/bin/activate

sample:    ## create ./sample-repo, a small repository with a known bug, to try the app
	$(VENV) && python -m repolens.devtools.sample_repo ../sample-repo

help:      ## list the targets
	@grep -E '^[a-zA-Z_-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

run:       ## the whole app from this clone on SQLite (API :8000, web :5173)
	./run-local.sh
stop:      ## stop the local stack
	./run-local.sh stop
logs:      ## tail the API log
	tail -f .run/api.log
dev-api:   ## API with auto-reload on SQLite
	$(VENV) && REPOLENS_ENV=$${REPOLENS_ENV:-dev} uvicorn repolens.main:app --reload --port 8000
dev-web:   ## Vite dev server (proxies /api to :8000)
	cd frontend && npm run dev

test: test-api test-web   ## all tests
test-api:  ## backend tests on SQLite
	$(VENV) && pytest -q
test-web:  ## frontend tests
	cd frontend && npm test
test-pg:   ## backend tests on PostgreSQL + pgvector (set REPOLENS_TEST_DATABASE_URL)
	$(VENV) && REPOLENS_TEST_DATABASE_URL=$${REPOLENS_TEST_DATABASE_URL:?set REPOLENS_TEST_DATABASE_URL} pytest -q

eval:      ## quality gate: documents, answer memory, routing vs the recorded baseline
	$(VENV) && python -m repolens.evals.suites --baseline ../evals/baselines/suites.json --check
eval-bugs:  ## real-bug eval from a repository's own fix commits: make eval-bugs repo=/path/to/repo
	$(VENV) && python -m repolens.evals.suites --suite bugs --repo $(repo) --cases 20
eval-baseline: ## record new baselines (only after an improvement you have reviewed)
	$(VENV) && python -m repolens.evals.suites --baseline ../evals/baselines/suites.json --update-baseline

changelog: ## new changelog draft in changelog/unreleased/: make changelog title="short title"
	@test -n "$(title)" || (echo 'usage: make changelog title="short title"' && exit 1)
	@mkdir -p changelog/unreleased
	@f=changelog/unreleased/$$(date +%F)-$$(echo "$(title)" | tr 'A-Z ' 'a-z-' | tr -cd 'a-z0-9-').md; \
	  sed 's/^# TITLE/# $(title)/' changelog/TEMPLATE.md > $$f && echo $$f
changelog-index: ## fold drafts into the version file and rebuild changelog/README.md
	python3 changelog/build_index.py

lint:      ## ruff, mypy and eslint
	$(VENV) && ruff check . && ruff format --check . && mypy repolens
	cd frontend && npm run lint
fmt:       ## format and auto-fix the backend
	$(VENV) && ruff check --fix . && ruff format .
e2e:       ## browser tests against the real API and web app (needs Playwright browsers: npx playwright install chromium)
	cd frontend && npm run e2e
typecheck: ## TypeScript
	cd frontend && npm run typecheck
check: lint typecheck test build eval   ## what CI runs (lint, types, tests, build, quality gate); browser tests and image scan run only in CI
build:     ## production build of the web app
	cd frontend && npm run build
migrate:   ## apply database migrations (uses REPOLENS_DATABASE_URL)
	$(VENV) && alembic upgrade head

backup:    ## Docker Compose: dump the database, and copy the generated secrets, to backups/
	@mkdir -p backups && f=backups/repolens-$$(date -u +%Y%m%dT%H%M%SZ).dump && docker compose exec -T db pg_dump -U repolens -d repolens -Fc > $$f && docker compose exec -T db pg_restore --list < $$f > /dev/null && echo "backup written: $$f"
	@f=backups/repolens-$$(date -u +%Y%m%dT%H%M%SZ).secrets.env; \
	if docker compose cp api:/data/secrets/repolens.env $$f >/dev/null 2>&1; then chmod 600 $$f; \
	echo "secrets written: $$f (keep a copy apart from the dump: together they open every saved connection)"; \
	else echo "no generated secrets to copy (set in .env, or the API has not started yet): keep your .env safe"; fi
restore:   ## Docker Compose: restore a dump into a NEW database: make restore file=backups/x.dump
	@test -f "$(file)" || (echo 'usage: make restore file=backups/repolens-<time>.dump' && exit 1)
	docker compose exec -T db psql -U repolens -d postgres -c 'create database repolens_restore'
	docker compose exec -T db pg_restore -U repolens -d repolens_restore --no-owner < $(file)
	@echo "restored into database repolens_restore; check it, then switch the API to it or restore over repolens"
up:        ## Docker: build and start
	docker compose up --build -d
down:      ## Docker: stop
	docker compose down
clean:     ## remove caches and build output (keeps your data)
	rm -rf frontend/dist backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache
