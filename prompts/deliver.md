# DELIVER: check, review and hand over one page

**Input:** the text and meta from `prompts/produce.md`, `{dir}/data/{slug}_clean.json`,
`{main_keyword}`.
**Output:** checked files in the data folder and a report.

## 1. Run the checks

From the repo root, one command runs every check of the page:

```bash
uv run llm-keywords check {slug} --lang {lang}
```

- It prints the verdict of each check, then the output of each one that is not PASS.
- Exit codes: 0 PASS, 1 WARNING, 2 FAIL or a run that failed.
- **A failed run** says nothing about the text: a `❌` line about a missing file, library or
  setting instead of the table, or an error message instead of findings in the output of a check,
  even under WARNING. Repair what it names and run again; the page is not ready until then.
- `Numbers` after the table holds the values for the report, on PASS too: main keyword density
  with its status, water, classic and academic nausea.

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

| Density Spam | Density Warning |
|--------------|-----------------|
| >3.0% | >2.5% |

- Main keyword: warning >2.5%, spam >3.0%. Read its line in `Numbers`: it counts the whole
  phrase.
- LOW, of the main or any other keyword, is information: leave the text as it is, a synonym
  stays a synonym.
- The spam limit also holds for each single word and stem group, so a short text reaches it soon.
- Water: 40-75%
- Classic Nausea: ≤3.5 (BLOCKER >4.0)
- Academic Nausea: ≤9.5% (share of the top lemma among repeated significant lemmas);
  a short text may go above it without spam
- `audit-brands` reports AI clichés, banned brands and city names.
- `validate.uniqueness` on its own compares all pages of the language; `check` counts only the
  pairs that name `{slug}`. A conflict of two other pages does not hold this one: report it apart.

## 3. Review

No check reads grammar or the meaning of a fact. The agent who reviews the text reads all of it:

- **Invented fact**, or a brand the shop does not sell: apply Facts of `prompts/produce.md`.
- **Water**, a sentence that does no job of `prompts/produce.md`: delete it.
- **Unnatural phrase**, a forced keyword or a language error: rewrite it as a seller would say it.
- **Repetition**, one thought twice or one word over twice in a paragraph: keep the best one.
- **Main keyword not answered**, what is sold and how to choose is unclear: rewrite that section.
- **Structure**, links, terms, or keywords in one cluster: correct by `prompts/produce.md`.

## 4. Fix and rerun

| Problem | Fix |
|--------|-----|
| Water >75% | Cut introductory words, shorten paragraphs |
| Water <40% | Join clipped phrases into normal sentences |
| Density >3.0% of a word or stem group (SPAM) | Replace some repeats of that word with a synonym or a pronoun |
| Nausea too high | Replace part of the repeats with synonyms |
| Coverage below the target | Look for a missed topic among the missing keys; none missed, leave the text |
| Competitor brand found | Remove it or name the kind of product |
| Same main keyword, H1, title or description as another page | Change it on the page it fits less |
| Leftover marker | Remove it with its unconfirmed fact, or put in the confirmed fact |
| Number, Latin word or link with no source | Apply Facts of `prompts/produce.md` |
| Text similar to another page | Rewrite the shared passages with facts of this page |

After a fix, the review's included, run `check` again. **The page is ready** when the review is
done, no FAIL, BLOCKER or SPAM is left, and the report names each WARNING left with its reason.
Only these may stay:

- coverage below the target with no topic missed;
- density of a word, water or nausea, when a fix would make the text worse;
- a city that `brief.md` confirms;
- a keyword shared with another page that fits both.

## 5. Report

The files stay in the data folder; nothing goes into git. Report:

```text
{slug} ({lang}): done | not done
Keywords: from the {lang} export | translated from the other language, volumes empty
Checks: the table and the RESULT line of `check`
Numbers: the `Numbers` lines of `check`
Warnings left: check, message, reason; or none
Other pages: conflicts between them; or none
Review: done
Owner questions: list; or none
Files: the text and the meta
```
