.PHONY: install install-dev test lint fmt clean run-example docker-build docker-run

install:
	uv sync

install-dev:
	uv sync --extra dev

test:
	uv run pytest tests/ -v

lint:
	uv run ruff check src/
	uv run mypy src/

fmt:
	uv run ruff format src/

clean:
	rm -rf runs/ __pycache__ .mypy_cache .ruff_cache dist builds *.egg-info
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true

# Run against a specific issue (set ISSUE env var)
run:
	uv run go-contributor run --issue "$(ISSUE)"

# Quick dry-run on a cobra issue (no edits made)
run-example:
	uv run go-contributor run --issue https://github.com/spf13/cobra/issues/2177 --dry-run

docker-build:
	docker compose build

docker-run:
	docker compose run --rm agent go-contributor run --issue "$(ISSUE)"

# Print current run artifacts
show-runs:
	ls -lt runs/ | head -20
