# Contributing

Set up once with `uv sync --locked`.

Before you open a pull request, run the checks:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest tests -q
```

Fix what they report, then run them again until all three pass.
