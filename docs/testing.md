# Testing

The project uses `pytest` with `pytest.ini` as the source of truth for test discovery and
default options. Coverage settings live in `.coveragerc`.

## Default Checks

```bash
uv sync --frozen
uv run poe check
uv build
```

- `poe check` runs `lock`, `lint`, `fmt`, `typecheck` and `test` in order and stops at the first failure.
- Each step also runs alone, for example `uv run poe test`.
- The steps and the coverage floor are defined once, in `[tool.poe.tasks]` of `pyproject.toml`.
- Plain `uv run` rewrites a stale `uv.lock` before `poe` starts; use `uv run --frozen poe check` to make the lock step fail instead.
- For one test file run `uv run pytest <path>`: the coverage floor applies only to `poe test`.

To inspect collection:

```bash
uv run pytest --collect-only -q
```

Coverage:

```bash
uv run pytest --cov=src/llm_keywords_pipeline --cov-report=term-missing
```

## Dependabot PRs

No remote CI runs on a Dependabot PR, and its branch never passes the local hooks. Check it
from a clean clone or worktree before merge:

```bash
git fetch origin
gh pr checkout <number> --detach
git merge --no-edit origin/main
uv sync --frozen
uv run --frozen poe check
```

- The local merge matters: a Dependabot branch can lag behind `main`, and the check must cover the state after merge.
- `--detach` keeps that merge commit off any branch; do not push it.

## Test Tiers

| Tier | Location | Purpose |
| --- | --- | --- |
| Unit | `tests/unit/` | Fast checks for isolated functions and deterministic behavior. |
| Integration | `tests/integration/` | File and pipeline interactions using fixtures or temporary paths. |
| Smoke | `tests/smoke/` | Broad sanity checks for important modules. |
| E2E | `tests/e2e/` | End-to-end scenarios when available. |
| Fixtures | `tests/fixtures/` | Synthetic public data used by tests. |

## Data-Required Tests

Some tests can run against production category/content datasets when they are available.
The public repository does not include those datasets. Such tests should either use
public fixtures or skip with an explicit reason when production data is absent.

Skips caused by missing production data are acceptable only when they are intentional and
documented. They should not hide failures in the default fixture-backed suite.

## Git Hooks

There is no remote CI: the git hooks in `hooks/` are the only gate. Enable both once per
clone; linked worktrees share the setting:

```bash
git config core.hooksPath hooks
```

- `hooks/pre-commit` runs the staged-file checks of `.pre-commit-config.yaml`: ruff check with fixes, ruff format and file hygiene.
- To run the same checks on the staged files without a commit: `uv run --frozen pre-commit run`. A bare `ruff check --fix` or `ruff format` also rewrites unstaged work.
- `hooks/pre-push` runs `uv run --frozen poe check` on the working tree, not on the pushed commit: commit or remove local changes first.
- A checkout of a commit without `hooks/` runs no hooks, and git gives no warning.
- `uv build` is not part of any hook; run it by hand when packaging changes.

If local commands change, update README (all three languages), this file and `tests/README.md` together.
