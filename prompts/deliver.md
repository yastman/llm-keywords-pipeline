# DELIVER: check and hand over one page

**Input:** the text and meta from `prompts/produce.md`, `{dir}/data/{slug}_clean.json`,
`{main_keyword}`.
**Output:** checked files in the data folder and a report.

## 1. Run the checks

From the repo root, one command runs every check of the page:

```bash
uv run llm-keywords check {slug} --lang {lang}
```

- It prints the verdict of each check, then the output of each one that is not PASS.
- Exit codes: 0 PASS, 1 WARNING, 2 FAIL; a missing file of the page is 2 with its path.
- The report needs numbers that a passing check does not print: take the main keyword density
  from `llm-keywords-density`, water and nausea from `llm-keywords-audit-water`.

The separate commands, for one check or its full output:

```bash
uv run llm-keywords-check-seo "{dir}/content/{slug}_{lang}.md" "{main_keyword}"

uv run llm-keywords-density "{dir}/content/{slug}_{lang}.md" \
  --slug {slug} --with-keywords {slug} --lang {lang}

uv run llm-keywords-audit-brands "{dir}/content/{slug}_{lang}.md"

uv run llm-keywords-audit-water "{dir}/content/{slug}_{lang}.md" --lang {lang}

uv run python -m llm_keywords_pipeline.validate.content "{dir}/content/{slug}_{lang}.md" \
  "{main_keyword}" --with-analysis {slug} --lang {lang}

uv run python -m llm_keywords_pipeline.validate.meta "{dir}/meta/{slug}_meta.json" \
  --keywords "{dir}/data/{slug}_clean.json" --lang {lang}

uv run python -m llm_keywords_pipeline.validate.uniqueness --lang {lang}

uv run python -m llm_keywords_pipeline.validate.sources "{dir}/content/{slug}_{lang}.md" \
  --meta "{dir}/meta/{slug}_meta.json"
```

Their exit codes, the flags that must not be left out and the ninth check, for shops with
`[structure.l2_forbidden]`: `AGENTS.md`, section Validators.

## 2. Read the result

The ranges are guardrails: a finished text stays inside them, and no word is added for their
sake. The code is the source (`core/config.py`, `validate/density.py`).

| Density Spam | Density Warning | Density Optimal |
|--------------|-----------------|-----------------|
| >3.0% | >2.5% | 1.0-2.5% |

- Main keyword: 1.0-2.5% (warning >2.5%, spam >3.0%). Read its row in `Target Keywords Check`:
  it counts the whole phrase. LOW in that row does not change the exit code.
- The spam limit also holds for each single word and stem group, so a short text reaches it soon.
- Water: 40-75%
- Classic Nausea: ≤3.5 (BLOCKER >4.0)
- Academic Nausea: 7-9.5% (share of the top lemma among repeated significant lemmas);
  a short text may stay above it without spam: name it in the report
- `audit-brands` reports AI clichés, banned brands and city names. A city stays only when
  `brief.md` confirms it.
- `validate.uniqueness` on its own compares all pages of the language, so a finding may concern two
  other pages; `check` counts only the pairs that name `{slug}`.
- `validate.sources` names what `brief.md` does not hold. A finding stays only when the catalog
  confirms it: name that source in the report.

## 3. Proofread

No check reads grammar or the meaning of a fact. Read the whole text and fix it yourself:

- spelling, agreement, punctuation;
- the same word more than twice in a paragraph;
- keywords spread over the text, not in one cluster;
- every brand is sold by the shop, every fact has a source in `brief.md`;
- structure, links and terms by `prompts/produce.md`.

## 4. Fix and rerun

| Problem | Fix |
|--------|-----|
| Water >75% | Cut introductory words, shorten paragraphs |
| Water <40% | Join clipped phrases into normal sentences |
| Density >3.0% of a word or stem group (SPAM) | Replace some repeats of that word with a synonym or a pronoun |
| Nausea too high | Replace part of the repeats with synonyms |
| Density <1.0% of the main keyword (LOW) | Put the main keyword in place of a synonym; do not add text |
| Competitor brand found | Remove it or name the kind of product |
| Same main keyword, H1, title or description as another page | Change it on the page it fits less |
| Leftover marker | Remove it with its unconfirmed fact, or put in the confirmed fact |
| Number, Latin word or link with no source | Check it in the catalog; not confirmed there, remove it |
| Text similar to another page | Rewrite the shared passages with facts of this page |

After a fix run `check` again. FAIL, BLOCKER and SPAM are fixed before the hand-over. A WARNING
or a LOW main keyword may stay only when the report names it with the reason.

## 5. Report

The files stay in the data folder; nothing goes into git. Report:

```text
{slug} ({lang}): done | not done
Keywords: from the {lang} export | translated from the other language, volumes empty
Checks: the table and the RESULT line of `check`
Numbers: main keyword density, water, classic and academic nausea
Warnings left: check, message, reason; or none
Proofread: yes
Owner questions: list; or none
Files: the text and the meta
```

"Done" means: no FAIL, BLOCKER or SPAM is left, and every WARNING and LOW is named.
