# Test Suite

Automated tests for `llm-keywords-pipeline` use `pytest`.

The source of truth for test strategy and commands is [../docs/testing.md](../docs/testing.md).

Default checks:

```bash
uv sync --frozen
uv run poe check
uv build
```

`poe check` runs the lockfile check, ruff (lint and format), mypy and the tests with the coverage floor.

Git hooks are the only gate (no remote CI). Enable both once per clone with
`git config core.hooksPath hooks`:

- `hooks/pre-commit` runs ruff check, ruff format and file hygiene on staged files.
- `hooks/pre-push` runs `poe check`.

Test layout:

```text
tests/
├── unit/          # isolated function tests
├── integration/   # file and pipeline interactions
├── e2e/           # end-to-end scenarios when available
├── smoke/         # broad sanity checks
├── fixtures/      # public synthetic test data
├── helpers/       # test utilities
└── conftest.py    # shared fixtures
```

Some tests are data-required and may skip when private category/content datasets are not
available. Public tests should prefer fixtures and `tmp_path`.
