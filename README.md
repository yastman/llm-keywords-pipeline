<div align="center">

# LLM Keywords Pipeline

**English · [Русский](README.ru.md) · [Українська](README.uk.md)**

**Keyword clustering and SEO content QA pipeline for Russian and Ukrainian e-commerce pages.**

**Turns a raw keyword list into clustered SEO groups, LLM-ready briefs, and measurable content checks: coverage, density, spam, wateriness, and nausea.**

<p>
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="uv" src="https://img.shields.io/badge/package%20manager-uv-6E56CF?style=for-the-badge">
  <img alt="Ruff" src="https://img.shields.io/badge/lint-ruff-46A758?style=for-the-badge">
  <img alt="Pytest" src="https://img.shields.io/badge/tests-pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white">
  <img alt="NLP" src="https://img.shields.io/badge/NLP-RU%20%2F%20UK-0E9F6E?style=for-the-badge">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-111111?style=for-the-badge">
</p>

</div>

```bash
uv sync --frozen
uv run poe check
uv build
```

---

## What Problem It Solves

SEO specialists often start with a messy keyword export: duplicates, synonyms, mixed
commercial and informational intent, raw search volumes, competitor notes, and a text
that may or may not cover the required semantics.

Doing that by hand does not scale. The hard part is not writing one category text. The
hard part is turning keyword research into a repeatable workflow:

- group raw keywords into usable clusters;
- separate primary, secondary, supporting, and commercial keywords;
- use competitor research when it exists;
- write or generate content from the clustered brief;
- check the finished text against the expected keyword set;
- catch over-optimization before the page is shipped.

This repository is that workflow packaged as a Python project.

---

## Core Workflow

### 1. Adapt keyword exports into JSON

The workflow starts from a keyword export, usually CSV or a structured keyword list.
That raw input is adapted into category JSON files so the rest of the pipeline can work
with one contract instead of spreadsheets.

The project keeps several paths for that handoff:

- raw category JSON, such as `categories/{slug}/data/{slug}.json`: produced outside this
  package (no module writes it); the pipeline only reads it;
- clustered clean JSON, such as `categories/{slug}/data/{slug}_clean.json`;
- master CSV sync into `_clean.json`.

The D+E fallback pattern prefers `_clean.json` first, then raw parsed JSON, then (RU only)
the structure CSV set in `[paths] semantics_csv` of `project.toml`. In practice,
`_clean.json` is the main working artifact for the next stages.

### 2. Cluster semantics

Keywords are grouped into practical SEO roles:

| Group | Purpose |
| --- | --- |
| `primary` | Main target terms for H1, intro, and core page intent. |
| `secondary` | Related terms that expand the page without changing intent. |
| `supporting` | Long-tail and contextual phrases for semantic depth. |
| `commercial` | Buy/price/order modifiers, often used for meta or commercial signals. |

The LLM agent assigns the groups; the CSV sync only puts a new keyword into `supporting`.

Duplicate and synonym cleanup tools normalize close variants, keep the `primary` keyword
or else the one with the highest volume, and remove the other duplicates.

### 3. Generate category research

In the full workflow, after clustering, the primary keyword, semantic
groups, entities, micro-intents, and product insights were used to generate a
`categories/{slug}/research/RESEARCH_PROMPT.md` file for an external web-research tool,
for example Perplexity Deep Research or an LLM agent with web search. The research
result was then saved into `categories/{slug}/research/RESEARCH_DATA.md`.

That research file is not just an attachment. It becomes the category brief for the
next stage: product facts, competitor structure, user intent, content gaps, required
blocks, FAQ ideas, and risks that should shape the final SEO text.

The public package keeps this stage as prompt and reference material. External research
runners and generated research outputs are intentionally outside this repository.

### 4. Produce SEO briefs and content

The `prompts/` directory documents a prepare/produce/deliver flow for LLM-assisted
writing. It reads clustered keywords, primary terms, entity dictionaries, content rules,
and web research before drafting or reviewing category content.

### 5. Validate the written text

The validators check whether the final markdown actually satisfies the brief. Entry
points:

| Command | Checks | Language |
| --- | --- | --- |
| `uv run llm-keywords-check-seo <file.md> "<main_keyword>"` | Primary keyword in intro and H2, keyword frequency. | From the path: a path starting with `uk/categories/` or containing `/uk/` → uk, else ru. |
| `uv run llm-keywords-density <file.md> --slug <slug> --with-keywords <slug>` | Keyword density (keywords from `--with-keywords`), stem groups, category substrings, spam/warning thresholds. | `--lang ru\|uk`, default ru. |
| `uv run llm-keywords-audit-brands <file.md>` | Blacklisted brands, city mentions, NER entities, AI fluff. Strict phrases give FAIL; any brand, city, AI-fluff or strict hit gives exit 1; NER entities are info only (no exit 1). Strict and AI-fluff lists follow the file's language (from the path). | From the path, as check-seo. |
| `uv run llm-keywords-audit-water <file.md>` | Water, classic nausea, academic nausea. | `--lang ru\|uk`, default ru. |
| `uv run python -m llm_keywords_pipeline.validate.content <file.md> "<primary_keyword>" --with-analysis <slug>` | H1/H2 structure, primary keyword in H1 and intro, core and commercial coverage (keywords from `--with-analysis`; without it coverage passes on zero keywords), water/nausea, blacklist, length, content standards, markdown lint, FAQ. | `--lang ru\|uk`, default ru; the blacklist check uses the same language. |
| `uv run python -m llm_keywords_pipeline.validate.meta <meta.json> --keywords <_clean.json>` | Title and description length, H1 present (FAIL), primary keyword (from `--keywords`; without it the check is skipped), `[meta] required_phrases` (FAIL) and `recommended_phrases` (WARNING) of `project.toml`. | `--lang ru\|uk`, else the meta's `"language"` key, else the path, else ru. |

Morphology-aware for both Russian and Ukrainian (pymorphy3 lemmas): check-seo keyword
matching, density keyword counts (keywords are counted by lemma n-grams), and core
coverage in validate.content. Not morphology-aware: commercial coverage (exact match),
density category substrings (ru and uk: `[density.category_substrings.<lang>]` of
`project.toml`, picked by `--lang`), and density stem groups for ru (Snowball stems; uk
groups by lemma). Water and nausea use natasha lemmas for ru and
pymorphy3 for uk; the metrics are defined in [Capabilities](#capabilities).

Markdown lint uses pymarkdownlnt and reports `SKIPPED` when it is not installed. No
validator checks grammar or spelling: that is the LLM proofreading step in
[prompts/deliver.md](prompts/deliver.md).

---

## Why It Is Useful

### For an SEO specialist

It converts keyword research into a controlled checklist: what to target, what to keep
out of the body, what to include in meta, and what to fix after the text is written.

### For LLM-assisted content

It treats LLM output as a draft that must pass deterministic checks. The model can write,
but the pipeline verifies coverage, structure, and over-optimization.

### For multilingual catalogs

The code handles Russian and Ukrainian text with language-aware tokenization,
stopwords, stemming, lemmatization, and morphology-aware keyword matching. The shared
tokenizer (`core/text`), the Ukrainian water audit, and the lemma matching of check-seo,
density and keyword coverage (validate.content) keep apostrophe words (`м'який`, with
`'`, `’` or `ʼ`; the keyword matching also reads `‘`) as one token, normalised to `'`. natasha NER and
morphology run only for Russian; for Ukrainian, audit-brands skips NER and the water audit
lemmatizes with pymorphy3.

---

## Capabilities

| Area | What it does |
| --- | --- |
| Keyword JSON adaptation | Turns the master CSV into `_clean.json` files used by the pipeline; reads raw category JSON made elsewhere. |
| Keyword clustering | Keeps the groups the LLM agent assigned in `_clean.json` and separates core and commercial intent. |
| Synonym cleanup | Detects near-duplicates and normalizes competing keyword variants. |
| Research prompt workflow | Turns clustered keywords/entities/product insights into a research prompt contract; public docs preserve `RESEARCH_PROMPT.md` → `RESEARCH_DATA.md` as the brief workflow. |
| Content validation | Checks H1, intro, headings, keyword coverage, and language-specific rules. |
| Density and spam | Counts keywords by lemma n-grams (exact) and single lemmas (partial), plus stem groups and category substrings, against warning/spam thresholds. |
| Water and nausea | Calculates water (stop-word share, calibrated), classic nausea (√ of the frequency of the most frequent lemma, function words excluded), academic nausea (top lemma share among repeated significant lemmas), and lemma repetition. |
| Generation | Produces meta artifacts and SQL exports. |
| Sync | Pushes the master CSV into clean JSON, updates volumes, and merges master keyword data (one row per category, type and phrase; the higher volume wins). |

---

## Project Structure

```text
src/llm_keywords_pipeline/
  analyze/      category analysis for LLM briefs, duplicate keywords
  audit/        water, nausea, and blacklist audits
  batch/        batch analysis and validation of RU categories
  core/         keyword matching, morphology, SEO rules, text utilities
  extract/      export of UK category texts to CSV
  generate/     meta and SQL export tools
  validate/     content, meta, heading, density, and structure validators
  sync/         CSV/master-data synchronization into _clean.json
tests/          pytest suite and public fixtures
prompts/        intake/prepare/produce/deliver LLM workflow templates
docs/           architecture, testing, research-workflow, and public-version notes
hooks/          git hooks: pre-commit and pre-push
scripts/        SQL upload to a database
archive/        old one-off scripts, reference only
.github/        Dependabot config
```

---

## Getting Started

Prerequisites: Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/yastman/llm-keywords-pipeline.git
cd llm-keywords-pipeline

uv sync --frozen
git config core.hooksPath hooks
uv run poe check
```

`uv run poe check` runs every check: lockfile, ruff (lint and format), ty and the tests with a coverage floor.

`git config core.hooksPath hooks` enables both git hooks, once per clone:

- `hooks/pre-commit` runs ruff (check and format) and file hygiene checks on staged files.
- `hooks/pre-push` runs `poe check`.

There is no remote CI: these hooks are the only gate.

`uv sync` installs the default groups `nlp`, `dev` and `test`. The `nlp` group holds
pymorphy3 with its Russian and Ukrainian dictionaries, natasha, pymorphy2-dicts-ru,
snowballstemmer and pymarkdownlnt. If a language's pymorphy3 dictionary is missing,
lemmatization emits a `RuntimeWarning` once and falls back to Russian stemming, so
Ukrainian lemmas are wrong.

Run a public fixture through one of the packaged CLI tools:

```bash
uv run llm-keywords-audit-brands tests/fixtures/valid_content.md --json
```

Coverage:

```bash
uv run pytest --cov=src/llm_keywords_pipeline --cov-report=term-missing
```

Optional local database demo:

```bash
cp .env.example .env
docker compose up
```

The Compose stack starts MariaDB and Adminer on localhost. It is a local demo, not a
production deployment recipe.

---

## Documentation

| Doc | What's in it |
| --- | --- |
| [AGENTS.md](AGENTS.md) | How an LLM agent runs the workflow: data layout, commands, validators. |
| [Architecture](docs/architecture.md) | Package map, workflow boundaries, and supported public surface. |
| [Testing](docs/testing.md) | Test tiers, default commands, local git hooks, data-required skips. |
| [Research Workflow](docs/research-workflow.md) | How clustered keywords became `RESEARCH_PROMPT.md`, `RESEARCH_DATA.md`, and a content brief. |
| [Public Version](docs/public-version.md) | What is included, what is omitted, and why prompts remain public. |
| [Prompt Templates](prompts/README.md) | Prepare/produce/deliver LLM workflow templates. |

---

## Public Boundary

This public repository keeps the engineering structure, tests, fixtures, and prompt
workflow. Production datasets, generated reports, and external LLM
orchestration are intentionally excluded; data-layout dependent modules remain as
reference implementations for compatible SEO projects.

---

## License

MIT. See [LICENSE](LICENSE).

---

Raw keywords are easy to export. This project turns them into clustered SEO work that
can be written, checked, and improved.
