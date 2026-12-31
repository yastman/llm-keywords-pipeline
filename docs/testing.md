# Testing

## Default Checks

```bash
uv sync --frozen
uv run poe check
```

- `poe check` stops at the first failure; each step also runs alone, for example `uv run poe test`.
- The steps and the coverage floor are in `[tool.poe.tasks]` of `pyproject.toml`.
- Plain `uv run` rewrites a stale `uv.lock` before `poe` starts; use `uv run --frozen poe check` to make the lock step fail instead.
- For one test file run `uv run pytest <path>`: the coverage floor applies only to `poe test`.

## Dependabot PRs

The branch of a Dependabot PR never passes the local hooks. Check it from a clean clone or
worktree before merge:

```bash
git fetch origin
gh pr checkout <number> --detach
git merge --no-edit origin/main
uv sync --frozen
uv run --frozen poe check
```

- The local merge matters: a Dependabot branch can lag behind `main`, and the check must cover the state after merge.
- `--detach` keeps that merge commit off any branch; do not push it.

## Category Fixtures

- `tests/fixtures/ru/` and `tests/fixtures/uk/` hold whole categories with invented text; `tests/fixtures/real_data.py` finds them.
- Tests never read category data under the repo root: the expected verdicts are exact, so no test skips for missing data.
- The defects in the `polirovalnye-pasty` and `ochistiteli-stekol` fixtures are intentional: tests expect WARNING and FAIL from them.

## Whole Command Path

- `tests/integration/test_whole_path.py` takes an invented shop, `tests/fixtures/whole_path/`, from the keyword export to the published page, in RU and UK.
- Run it after a change to what a command reads, writes or prints: the tests of one command do not show that the next one still takes its file.
- A new command of the path, or a new file a command writes, needs its step or its name added there by hand: the test ends with the exact list of files in the shop.

## Bad Inputs

The set gives each check, `merge`, `sync` and `clean` the files that owners and editors spoil:
missing, empty, in another encoding, broken, with an empty value, cleared. It is the cases of
`tests/integration/test_bad_inputs.py` and the tests of other files named there in `HELD`.

Before a PR that changes a check or `sync`, run the whole set:

```bash
uv run --frozen poe check
```

- `uv run --frozen pytest tests/integration/test_bad_inputs.py --no-cov` is only a part, for quick runs while you edit: it checks that the tests in `HELD` exist and does not run them.
- Take the expected verdict of a new case from `docs/validators.md` or `prompts/`, never from the output of the command.
- Where they are silent, a command reads the file correctly or names the reason; a traceback or a silent loss is a failure.
- A command that passes a bad input without a word keeps the case with `gap`, an expected failure: correct the code in a task of its own, never the expectation.
- `gap` covers only that silent PASS: a crash or a changed shop file stays a failure.
- A corrected command turns its `gap` case red: delete the `gap`.
- Spoil one thing in a good file: with a second defect the case passes for the wrong reason.
- An input that an existing test holds is named in `HELD`, not written a second time.

## Git Hooks

There is no remote CI: the git hooks in `hooks/` are the only gate. Enable both once per
clone; linked worktrees share the setting:

```bash
git config core.hooksPath hooks
```

- `hooks/pre-commit` runs the staged-file checks of `.pre-commit-config.yaml`.
- To run the same checks on the staged files without a commit: `uv run --frozen pre-commit run`. A bare `ruff check --fix` or `ruff format` also rewrites unstaged work.
- `hooks/pre-push` runs `uv run --frozen poe check` on the working tree, not on the pushed commit: commit or remove local changes first.
- `hooks/pre-push` prints nothing until the checks end, so a silent push of a minute or two is not a hang.
- A checkout of a commit without `hooks/` runs no hooks, and git gives no warning.
- `uv build` is not part of any hook; run it by hand when packaging changes.
