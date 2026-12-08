.PHONY: lint test test-data demo report

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run pyright

test:
	uv run pytest

test-data:
	uv run pytest -m data

demo:
	uv run triagedesk demo

report:
	uv run triagedesk report
