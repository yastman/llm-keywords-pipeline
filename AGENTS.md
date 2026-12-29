# AGENTS.md

Guide for an LLM agent that uses this repo to turn a shop's keywords into category texts
and meta, in Russian (RU) and Ukrainian (UK), and to check them.

## Roles

You do the content work: map keywords to categories, group them, write the brief, texts and
meta. The package is the data format plus deterministic checks. A text is done when the
validators pass, not when it reads well.

## Data stays out of git

The repository is public. Keyword exports, `_clean.json` files, client texts and meta never
go into a commit; before a commit, `git status` lists no data file. Tests use
`tests/fixtures/` only.

## Where data lives

Keep data in a directory outside the clone and always point the package at it: unset, the root
is the repo itself, where your files could get into a commit.

```bash
export LLM_KEYWORDS_PROJECT_ROOT=/path/to/shop-data
```

```text
$LLM_KEYWORDS_PROJECT_ROOT/
  brief.md                                   shop facts; validate.sources compares a page with it
  project.toml                               shop settings, see Shop settings
  categories/{slug}/data/{slug}_clean.json   grouped keywords (RU)
  categories/{slug}/content/{slug}_ru.md     category text (RU)
  categories/{slug}/meta/{slug}_meta.json    meta (RU)
  uk/categories/{slug}/...                   same for UK; text is content/{slug}_uk.md
  data/ru_semantics_master.csv               master CSV (RU): keyword,volume,category,type,use_in
  data/uk_semantics_master.csv               master CSV (UK), same columns
  key_all.csv                                volume export (RU): columns "Ключевое слово","Показов в месяц"
  uk_key_all.csv                             volume export (UK), same columns
  <[paths] semantics_csv>                    structure CSV (L1:/L2:/L3: rows), optional
```

`_clean.json` (example: `tests/fixtures/sample_clean.json`):

- `keywords` is a dict of groups `primary`, `secondary`, `supporting`, `commercial`.
- `primary[0]` is the main keyword.
- `commercial` entries carry `"use_in": "meta_only"` and go into meta, not the text.
- Synonyms sit in a top-level `synonyms` list.

Meta file: `{"h1": "...", "meta": {"title": "...", "description": "..."}}`, plus an optional
`"language": "ru"` or `"uk"`.

## Workflow

Run commands from the repo root with `uv run`. Pass every data file as an absolute path,
`"$LLM_KEYWORDS_PROJECT_ROOT/..."`: a relative argument resolves against the current
directory, not the data root.

0. **Intake** by `prompts/intake.md`: `brief.md` and `project.toml` come before any keyword
   is grouped or dropped.
1. **Keywords in.** Each language takes its keywords from its own export. Translation from the
   other language is the extra path, only for a language with no export: skip this step for it.
   The slug of a category is the last part of its URL;
   with no readable URL, transliterate the category name. Give each keyword of the owner's export a category slug and a type
   (`keyword` or `synonym`) and write `data/{lang}_semantics_master.csv`. Drop a keyword only by
   a rule of `brief.md`.
2. **Per-category JSON** by `prompts/prepare.md`: sync the CSV of the language into `_clean.json`
   files (`--lang uk` for Ukrainian), then move each file's keywords into the four groups. For a
   language with no export, make each `_clean.json` yourself by translating and adapting the other
   language's one. A translated keyword gets an empty volume, never the volume of its source.
3. **Brief.** `uv run python -m llm_keywords_pipeline.analyze.category <slug> [--lang uk] [--json]`
   gives the keyword groups and the coverage target.
4. **Text and meta** by `prompts/produce.md`, which alone defines the text structure. For
   meta drafts from a template:
   `uv run python -m llm_keywords_pipeline.generate.all_meta --dry-run [--lang uk]`; without
   `--dry-run` it writes the missing files, with `--force` it overwrites existing ones. A
   category without a main keyword gets no file: group its keywords first.
5. **Validate and fix** by `prompts/deliver.md`: run
   `uv run llm-keywords check <slug> --lang ru|uk`, fix the text and rerun until it exits 0.
   A WARNING you leave in place is named, with the reason, in the hand-over. The hand-over
   report also says when the keywords are translated.
6. **Hand over** the files under the data root. An OpenCart shop can also take them as SQL:
   `docs/opencart.md`.

## Validators

`uv run llm-keywords check <slug> --lang ru|uk` runs every check of one page and gives one verdict:

- It finds the text, meta and keywords by the slug and passes the keyword source and the language.
- With `[structure.l2_forbidden]` set it runs `validate.structural` too.
- Exit codes: 0 PASS, 1 WARNING, 2 FAIL or a missing file of the page.
- An audit-water BLOCKER is FAIL, its WARNING is WARNING; any audit-brands hit is WARNING.
- `validate.uniqueness` counts only the pairs that name the page.
- `Numbers` shows the main keyword density with its status, water and nausea on PASS too.
- A check that cannot run is never PASS.

The separate commands, for one check or its full output:

| Command | Checks | Language |
| --- | --- | --- |
| `uv run llm-keywords-check-seo <file.md> "<main_keyword>"` | Main keyword in intro, upper limits of its frequency; H2 with it as information | from the path: `/uk/` in it or `uk/categories/` at its start → uk, else ru |
| `uv run llm-keywords-density <file.md> --slug <slug> --with-keywords <slug>` | Density of each category keyword except `commercial`, of words, stem groups and category substrings; spam | `--lang ru\|uk`, default ru |
| `uv run llm-keywords-audit-brands <file.md>` | Brands, cities, strict phrases, AI fluff | from the path |
| `uv run llm-keywords-audit-water <file.md>` | Water, classic and academic nausea | `--lang ru\|uk`, default ru |
| `uv run python -m llm_keywords_pipeline.validate.content <file.md> "<main_keyword>" --with-analysis <slug>` | H1/H2 structure, keyword in H1 and intro, core coverage, water, blacklist, markdown lint; as information: `commercial` phrases found in the text, word count, FAQ | `--lang ru\|uk`, default ru |
| `uv run python -m llm_keywords_pipeline.validate.meta <meta.json> --keywords <_clean.json>` | Title and description length, main keyword, H1 present and no colon in the title (FAIL), `[meta] required_phrases` (FAIL) and `recommended_phrases` (WARNING) | `--lang ru\|uk`, else the meta's `"language"`, else the path, else ru |
| `uv run python -m llm_keywords_pipeline.validate.uniqueness` | All categories of the data root against each other: same main keyword, H1, title or description (FAIL), same other keyword or similar text (WARNING) | RU and UK, each apart; `--lang ru\|uk` for one |
| `uv run python -m llm_keywords_pipeline.validate.sources <file.md> --meta <meta.json>` | Text and meta against `brief.md`: leftover `[ПІДТВЕРДИТИ…]`, `[ПОДТВЕРДИТЬ…]` or placeholder such as `{main_keyword}` (FAIL); number, Latin word or internal link with no source (WARNING) | from the path |

- `--lang` also picks the RU or UK `_clean.json`.
- Always pass the keyword source (`--with-keywords`, `--with-analysis`, `--keywords`): without
  it coverage and the meta keyword check pass on zero keywords, and density counts no phrase.
- Exit codes of the separate commands: 0 PASS, 1 WARNING, 2 FAIL. Exceptions:
  audit-brands exits 1 for any hit, and audit-water exits 0 on a WARNING, 1 on a BLOCKER.
- A broken `project.toml` is exit 2 in `check` and in all eight, with one line naming
  the file and the key or the parse error.
- `validate.meta --all` scans `./categories` and `./uk/categories` of the current directory:
  run it from the data root with `uv run --project <repo> ...`.
- With `[structure.l2_forbidden]` set there is a ninth command,
  `uv run python -m llm_keywords_pipeline.validate.structural`. It takes no arguments and exits
  2 only on an `L2 Forbidden` line; read its other `[X]` rows in the output.
- Limits live in code: `QUALITY_THRESHOLDS` in `core/config.py`, density in
  `validate/density.py`, both under `src/llm_keywords_pipeline/`.
- `validate.sources` wants the word after a number in `brief.md` too: «500 г» has no source in
  «500 шт».
- `validate.sources` accepts any mention in `brief.md`, a date or a file name included: no finding
  is not proof of a fact.
- `validate.sources` does not check the meaning of a phrase, brands in Cyrillic or converted units
  (0,5 кг for 500 г).
- No validator checks grammar or spelling: proofread by `prompts/deliver.md`.

## Shop settings

Rules of one shop or niche live only in `project.toml` of the data root. Every key, with a
comment: `project.toml.example`. Set only the keys the shop needs; `prompts/intake.md` says
which the brief fills. With no file no shop rule applies, and the generic RU/UA city check
stays on.

## Changing the code

Tests and git hooks: `docs/testing.md`. Package map: `README.md`, section Repository.
