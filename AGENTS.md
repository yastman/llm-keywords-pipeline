# AGENTS.md

Guide for an LLM agent that uses this repo to turn a shop's keywords into category texts
and meta, in Russian (RU) and Ukrainian (UK), and to check them.

## Shops

Each shop is one folder in `shops/`, a git-ignored link to a folder outside the clone. "Work on
SweetBox" means `shops/sweetbox/`: read its `brief.md` first, it holds every fact, condition, ban
and the tone of the shop. No category named: ask which one.

- Start every shell call that runs a command, from the repo root, with this line; an export does
  not last until the next call:

  ```bash
  export LLM_KEYWORDS_PROJECT_ROOT="$PWD/shops/sweetbox"
  ```

  The shop folder is then the data root of every command. Unset, the root is this public repo
  itself, where your files could get into a commit.
- On what a page says and how, the brief wins over `prompts/`. It changes neither the checks nor
  the rules of the next section: a brief rule that fails a check is a question for the owner.
- `rg` and `fd` skip the link: give them the path `shops/<shop>`.
- No such folder: look for a close name in `ls shops/`; none means a new shop, so create the
  folder. In a folder without `.git` run `git init`; one without `brief.md` starts with the intake.
- No `shops` link: in a linked worktree copy the link of the main checkout; in a new clone ask the
  owner for the folder, then `ln -s <folder> shops`.

## Data stays out of this repository

It is public. Keyword exports, `_clean.json` files, client texts, meta and real shop names never go
into its files, commits, issues or PRs; before a commit, `git status` lists no data file.

Each shop folder is its own local git repository. Commit there after each finished page and each
change to `brief.md` or `project.toml`; add no remote unless the owner asks.

## Where data lives

```text
$LLM_KEYWORDS_PROJECT_ROOT/
  brief.md                                   everything about the shop
  project.toml                               what a command reads, see Shop settings
  structure.md                               proposed categories and the owner's answer
  clean_keywords_{lang}.csv                  rows of the export: kept, merged or excluded
  structure_keywords_{lang}.csv              place of each keyword, the reason of each dropped one
  sources/                                   files of the owner: price lists, answers, keyword exports
  categories/{slug}/data/{slug}_clean.json   grouped keywords (RU)
  categories/{slug}/content/{slug}_ru.md     category text (RU)
  categories/{slug}/meta/{slug}_meta.json    meta (RU)
  uk/categories/{slug}/...                   same for UK; text is content/{slug}_uk.md
  data/ru_semantics_master.csv               master CSV (RU): keyword,volume,category,type,use_in
  data/uk_semantics_master.csv               master CSV (UK), same columns
  data/tasks/                                output of `synonyms report`; the UK file starts with uk_
  key_all.csv                                volume export (RU), columns: [volumes] of project.toml
  uk_key_all.csv                             volume export (UK), same columns
  <[paths] semantics_csv>                    structure CSV (L1:/L2:/L3: rows), optional
```

In `_clean.json` (example: `tests/fixtures/sample_clean.json`) a `keyword` has a meaning of its own
and sits in a group; a `synonym` only rewords one, sits in the top-level `synonyms` list, and
neither `llm-keywords brief` nor a check reads it.

## Workflow

Run commands from the repo root with `uv run`. Pass every data file as an absolute path,
`"$LLM_KEYWORDS_PROJECT_ROOT/..."`: a relative argument resolves against the current
directory, not the data root.

0. **Intake**, once per shop, by `prompts/intake.md`: `brief.md` and `project.toml` come before
   any keyword is grouped or dropped.
1. **Keyword cleanup** by `prompts/clean.md`, for each export: `uv run llm-keywords clean` merges the
   duplicates, you decide on typos, the other language and junk.
2. **Category structure** by `prompts/structure.md`. Once per shop, also for one with no categories
   yet: you propose which categories to keep, create, merge, rename or not create, and stop until the
   owner approves. For each export: every keyword gets its place in `structure_keywords_{lang}.csv`.
3. **Keywords in**, for each language that has its own export. The slug of a category is the last
   part of its present URL; with no readable URL, transliterate the category name. Once approved it
   never changes, even when the URL does. Give each keyword with the place `category` in
   `structure_keywords_{lang}.csv` its slug there, also `home`, and the type `keyword`, and
   write `data/{lang}_semantics_master.csv`. Merged rows do not go into the master CSV;
   the type `synonym` comes from `synonyms cleanup`, `prompts/prepare.md`. Before you drop a keyword,
   also one that fits no category: `prompts/intake.md`, section Excluding keywords.
4. **Per-category JSON** by `prompts/prepare.md`, also for a language with no export.
5. **Text and meta** by `prompts/produce.md`. Meta drafts from a template:
   `uv run llm-keywords meta --dry-run [--lang uk]`; without `--dry-run` it writes every missing
   file of the language, with `--force` it also overwrites existing ones, edited or not.
6. **Check, review and report** by `prompts/deliver.md`: it alone says how to run the checks
   and when a page is ready.
7. **Hand over** the files under the data root. An OpenCart shop can also take them as SQL:
   `docs/opencart.md`.

## Validators

One command runs every check of a page: `prompts/deliver.md`. Before you run one check on its own,
or to see what a check covers, its options and exit codes: `docs/validators.md`.

## Shop settings

The code holds no rule of one shop or niche. `brief.md` holds them all; `project.toml` repeats
those a command checks, with the settings a command needs. Every key, with a comment:
`project.toml.example`. Set only the keys the shop needs; `prompts/intake.md` says which the brief
fills.

## Changing the code

Tests and git hooks: `docs/testing.md`. Package map: `README.md`, section Repository.

- Integration branch: main
- Before a PR that changes a check or `sync`, run the whole set of bad inputs, which stands in several
  test files: `uv run --frozen poe check`. How the set works: `docs/testing.md`, section Bad Inputs.
- An error in how a command takes a file, of a class the set does not hold yet: add its case there in
  the PR that corrects it.
