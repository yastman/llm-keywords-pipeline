# DELIVER: check, review and hand over one page

**Input:** the text and meta from `prompts/produce.md`, `{dir}/data/{slug}_clean.json`,
`{main_keyword}`.
**Output:** checked files in the shop folder and a report.

## 1. Run the checks

From the repo root, one command runs every check of the page:

```bash
uv run llm-keywords check {slug} --lang {lang}
```

- It prints the verdict of each check, then the output of each one that is not PASS. On PASS
  `validate.uniqueness` still names a category whose `_clean.json` has no keywords.
- Exit codes: 0 PASS, 1 WARNING, 2 FAIL or a run that failed.
- **A failed run** says nothing about the text: a `❌` line about a missing file, library or
  setting instead of the table, or an error message instead of findings in the output of a check,
  even under WARNING. Repair what it names and run again; the page is not ready until then.
- `Numbers` after the table holds the values for the report, on PASS too: main keyword density
  with its status, water, classic and academic nausea.

The separate commands, for the full output of one check, and the ninth check, for shops with
`[structure.l2_forbidden]`: `docs/validators.md`.

## 2. Read the result

The ranges are guardrails: a finished text stays inside them, and no word is added for their
sake. The code is the source (`core/config.py`, `validate/density.py`).

- Main keyword: density warning >2.5%, spam >3.0%, both only from the 8th use.
  Read its line in `Numbers`: it counts the whole phrase.
- LOW, of the main or any other keyword, is information: leave the text as it is, a synonym
  stays a synonym.
- The same limit holds for each other phrase, word, stem group and `primary` substring. No limit of
  their own: function words, words of one or two characters, table cells.
- Water: 40-75%
- Classic Nausea: ≤3.5 (BLOCKER >4.0)
- Academic Nausea: ≤9.5% (share of the top lemma among repeated significant lemmas);
  a short text may go above it without spam
- `validate.uniqueness` on its own compares all pages of the language; `check` only the pairs
  that name `{slug}`. A conflict of two other pages does not hold this one.

## 3. Review

No check reads grammar or the meaning of a fact. The reviewer is another agent, not the author: give
it the text, the meta, `brief.md`, `prompts/produce.md` and this section; it returns findings, you fix
them. Only if you cannot start one, review it yourself. The reviewer reads all of it:

- **Invented or distorted fact**, or a brand the shop does not sell: for each number, property, use,
  advice, comparison and conclusion find the line of `brief.md` that says it of the same product, not
  a keyword or an open question; none: apply Facts of `prompts/produce.md`. **Banned by `brief.md`:**
  compare the text and the meta with each line of its section `Bans` and take out what a line bans;
  then meet each line of `Page rules` and `Required wording`.
- **Water**, a sentence that does no job of `prompts/produce.md`: delete it.
- **Unnatural phrase**, a forced keyword or a language error: rewrite it as a seller would say it.
- **Repetition**, one thought twice or one word over twice in a paragraph: keep the best one.
- **Main keyword not answered**, what is sold and how to choose is unclear: rewrite that section.
- **Structure**, links (also one to a category not on the site yet), terms, or keywords in one
  cluster: correct by `prompts/produce.md`.

## 4. Fix and rerun

| Problem | Fix |
|--------|-----|
| Water >75% | Cut introductory words, shorten paragraphs |
| Water <40% | Join clipped phrases into normal sentences |
| Density >3.0%, used more than 7 times (SPAM), for what section 2 gives a limit | Replace some repeats with a synonym or a pronoun |
| Nausea too high | Replace part of the repeats with synonyms |
| Coverage below the target | Look for a missed topic among the missing keys |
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
- a number whose fact `brief.md` states in the other language;
- a keyword shared with another page that fits both;
- an absent phrase of `[meta] recommended_phrases` that does not fit the description.

**Links of the shop**, once the pages of this run are ready:

```bash
uv run llm-keywords links --lang {lang}
```

Its findings are warnings and hold no page back. Run `check` again on each page you edit.

- `no other text links to it`: add a link on another page only where it fits what the text says;
  no such place, leave it and report it.
- `not in the category list`: take the link off, keep the words. A renamed category gets a link again
  once `Categories` holds its new URL and no redirect waits; the other language by its line of `Facts`.
- `generic link text`: the link text names the category.

## 5. Report

The files stay in the shop folder. Report by the form below; once the owner has published the page, run
`uv run llm-keywords published {slug} --lang {lang}` (`docs/validators.md`, The page on the site).

- The second language and a temporary address need `--url`; `Categories` keeps the permanent one.
- `file:` and `page:` differ, `brief.md` confirms the file: the site is wrong, write to the owner the
  page, the place, what stands there and what to put. It does not: ask the owner; a new fact goes into
  `brief.md`, then into the file, then `check` again.
- `Response …, not 200`: the content is `not checked`. Write to the owner the address, the status and
  the redirect target; run it again at the working address.
- `Closed from indexing`: ask the owner to open the page; a site not launched yet, at the launch.
- After a correction run it again, until exit code 0; the text stays `done` meanwhile. Link addresses
  and products are not compared: open each link of the text, look at the products.

```text
{slug} ({lang}): done | not done
Keywords: from the {lang} export | translated from the other language, volumes empty
Checks: the table and the RESULT line of `check`
Numbers: the `Numbers` lines of `check`
Warnings left: check, message, reason; or none
Other pages (line only after a separate `validate.uniqueness` run): their conflicts; or none
Links of the shop: findings of `llm-keywords links` left, reason; or none
Review: by another agent | by the author
Published: not yet | the same | differs: what, sent to the owner | not checked: reason
Owner questions: list; or none
Files: the text and the meta
```
