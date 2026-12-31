# LLM Keywords Pipeline

**English · [Русский](README.ru.md) · [Українська](README.uk.md)**

Keywords in, category texts and meta tags out, every text checked. For any online shop, in
Russian and Ukrainian.

An LLM agent (Claude Code, Codex or another one that reads files and runs commands) groups
the keywords and writes the texts. The Python package moves keywords between CSV and JSON,
builds the brief and checks what the agent wrote. The package calls no LLM and needs no API
key.

## How it works

| Step | Who | Result |
| --- | --- | --- |
| 0. Intake: facts about the shop | agent asks, the owner answers | `brief.md`, `project.toml` |
| 1. Keyword cleanup: duplicates, typos, junk | `uv run llm-keywords clean`, then the agent | `clean_keywords_{lang}.csv` |
| 2. Category structure: keep, create, merge, rename | agent proposes, the owner approves | `structure.md`, the approved list in `brief.md` |
| 3–4. Keywords: split by category, group | agent and `uv run llm-keywords sync` | `{slug}_clean.json` per category |
| 5. Text and meta | agent | `{slug}_ru.md` or `{slug}_uk.md`, `{slug}_meta.json` |
| 6. Checks | validators; the agent fixes and reruns | a text that passes |
| 6. Links between categories | `uv run llm-keywords links`, then the agent | each finding corrected or reported |
| 7. Publication | the owner, then `uv run llm-keywords published` | the page shows the text and meta of the files, or a list of differences |

The files are the result: publish them on any platform. For OpenCart there is an optional
[SQL export](docs/opencart.md).

## Install

You need Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/yastman/llm-keywords-pipeline.git
cd llm-keywords-pipeline
uv sync --frozen
uv run llm-keywords-audit-brands tests/fixtures/valid_content.md   # try a check
```

## Use it for your shop

1. Keep your shops in one folder outside the clone, each shop in its own folder, and link it into
   the clone as `shops` (git ignores the link):

   ```bash
   mkdir -p /path/to/shops/sweetbox/sources
   ln -s /path/to/shops shops
   ```

   Put your keyword exports and price lists into `sources/` of the shop.

2. Start your agent in the clone and tell it, for example:

   > Read AGENTS.md. Work on SweetBox, the site is https://shop.example, the keywords are in
   > sources/keywords.csv.
   > Start with the intake, then write the text and meta for one category.

3. The agent checks each page with one command; you can run it too:

   ```bash
   export LLM_KEYWORDS_PROJECT_ROOT="$PWD/shops/sweetbox"
   uv run llm-keywords check <slug> --lang ru   # PASS, WARNING, FAIL
   ```

   For a Ukrainian page pass `--lang uk`. `uv run llm-keywords --help` lists the other steps.

4. An agent reviews every text before the hand-over, by the list in
   [prompts/deliver.md](prompts/deliver.md#3-review); it asks you only about open facts.

The code has no rules of a particular shop or niche. They all live in the shop's folder: `brief.md`
is the one document about the shop (facts, conditions, bans, tone), `project.toml` holds what a
command reads (brand, slugs, required phrases, banned brands; see
[project.toml.example](project.toml.example)).

## What is checked

- the main keyword in H1, intro, title and description;
- coverage of the category's keywords, density and spam;
- water (scaled share of function and filler words) and nausea (repetition of one word);
- competitor brands, cities, clichés and AI phrases;
- length of title and description, required phrases, heading structure;
- the same keywords, meta or text in different categories;
- numbers, Latin words and internal links with no source, leftover markers;
- links between categories: a category no other text links to, a link outside the category list, a generic link text;
- the published page: its title, description, H1 and text against the files, a ban on indexing.

Commands and exit codes: [docs/validators.md](docs/validators.md).

## Limits

- Texts, checks, CSV sync and synonym cleanup work in Russian and Ukrainian.
- A language with no keyword export gets translated keywords:
  [prompts/prepare.md](prompts/prepare.md#1-get-the-keywords-into-the-file).
- No check covers grammar or the meaning of a fact.
- The project goes from keywords to categories, texts and meta, and to the check that the site shows exactly them; a site audit (canonical, hreflang, speed, sitemap, product cards, writing to the site) is not part of it.
- Density, water and nausea limits are editing hints, not search engine rules.

## Repository

```text
AGENTS.md              instructions for the agent: shops, data layout, workflow
prompts/               what the agent follows: intake, clean, structure, prepare, produce, deliver
project.toml.example   every shop setting, commented
src/llm_keywords_pipeline/
  sync/                CSV to _clean.json and back, search volumes, cleanup of a raw export
  core/                config, keyword matching, morphology, duplicate keywords
  analyze/             category brief
  generate/            meta drafts, SQL export
  validate/, audit/    the checks
  extract/             Ukrainian texts to CSV
docs/                  the checks one by one, testing and git hooks, OpenCart export
```

To change the code, read [docs/testing.md](docs/testing.md) first.

## License

MIT. See [LICENSE](LICENSE).

The Ukrainian dictionary `pymorphy3-dicts-uk` is installed as a dependency, not copied here: its
code is MIT, its data CC BY-SA 3.0.
