# CLEAN: keyword cleanup before the category structure

Step 1 of the workflow in `AGENTS.md`, once per keyword export. The command merges what it can prove;
you decide the rest by the rules below.

**Input:** `brief.md` and the keyword export of each language, a file in `sources/`. No export: go on
with `prompts/structure.md`.
**Output:** in `$LLM_KEYWORDS_PROJECT_ROOT/`, for each export:

- `clean_keywords_{lang}.csv`: every row of the export with the status `kept`, `merged` or `excluded`;
- `structure_keywords_{lang}.csv`: so far only the `excluded` rows, each with its reason. The reason
  stands nowhere else.

**Done when:** you have read every merge and every `kept` row, and the counts of section 4 match.

## 1. Run the command

```bash
uv run llm-keywords clean "$LLM_KEYWORDS_PROJECT_ROOT/sources/keywords.csv" --lang {lang} \
  --output "$LLM_KEYWORDS_PROJECT_ROOT/clean_keywords_{lang}.csv"
```

- Run it for the exports of all languages first: section 3 moves rows between their files.
- The two files of an earlier export: check that the shop's git has them committed, then delete them.
  The command replaces no file.
- From here on edit the result file, never the export.

## 2. Check the merges

The command merges case, spaces, punctuation, word order and word forms, and does not compare
prepositions. So read the list `Merged:` line by line: do both keywords ask for the same goods?

- **False merge:** «коробки для цукерок» (boxes) under «цукерки в коробках» (sweets). Undo it in the
  row of the wrong keyword: `status` `kept`, `merged_into` empty.
- Several rows left the same group and mean the same («коробки для цукерок», «коробка для цукерок»):
  only the one with the highest volume is `kept`, the others are `merged` into it.
- **Missed merge:** with «без» the command keeps the word order apart. «без цукру цукерки» means
  «цукерки без цукру»: merge the lower volume into the higher.
- **Kept spelling with a stray sign** («цукерки оптом!»): correct its `keyword` cell, the volume stays.

To merge a row by hand: `status` `merged`, `merged_into` the keyword of the row that stays, exactly as
written there. Volumes are never added up. After each change `merged_into` of the whole group names a
row that is not `merged` itself.

## 3. Decide on each kept row

Read all `kept` rows, not only the marked ones: the command guesses no typos and marks a foreign word
only by its letters, so «сахар оптом» in a `uk` list has no mark.

| Row | Do |
| --- | --- |
| Typo: «цукерки опотм» | Merge into the correct spelling, also when the typo has more volume. No such row: correct the `keyword` cell. Not sure it is a typo: ask |
| Other language: «конфеты оптом» in a `uk` list | Move it, see below |
| Another brand | Not among the brands of `Assortment`, or in `Bans`: exclude. The brief lists no brands, or the word may be no brand: ask |
| Retail or wholesale: «цукерки роздріб» | The brief says the shop does not sell that way: exclude. It does not say: ask |
| Other rule of `Keyword rules` or `Bans` | Exclude |
| Informational («цукерки рецепт») or irrelevant («іграшки оптом»), no rule of the brief on it | Leave it `kept`: `prompts/structure.md`, section 3, gives it the place `none`, and the proposal shows it to the owner |
| One keyword for two categories | Merge: one row stays, `prompts/structure.md`, section 3, gives it one page |
| Mark `different_volumes` | The highest volume stays. Many such rows: ask which region or period counts |

**Exclude:** only by a rule or a fact of `brief.md`.

1. `status` `excluded`. The rows merged into it stay `merged`.
2. Add the row to `structure_keywords_{lang}.csv`, columns and `place` by `prompts/structure.md`,
   section 3; `category` stays empty until that step. The reason cites the brief:
   `brief: wholesale only`.

**Move** to the list of the other language:

1. Exclude the row here with the place `excluded` and the reason `moved to ru`.
2. Add it at the end of `clean_keywords_ru.csv` with its volume, the status `kept` and the mark
   `moved_from_uk`; if that list has the keyword already, in any word order
   or form, add nothing. Then this table applies to it
   there.

- The brief does not list that language: only exclude, `brief: languages uk`.
- The shop has the language but no export of it: ask for one, the rows stay `kept`. The owner has
  none: only exclude, `brief: own keyword export uk only`.

**Ask:** one message for all doubts, one question per kind with its keywords, not one per keyword.

- Write each question into `Open questions` of `brief.md`; its rows stay `kept`, and
  `prompts/structure.md` holds them back until the answer.
- An answer goes into `brief.md` with its source, then the rule applies to every row of its kind.

## 4. Reconcile

Count with a command, for each file:

- `kept` + `merged` + `excluded` = `Rows with a keyword` in the output of the command + the rows marked
  `moved_from_…`;
- the `excluded` rows = the rows of `structure_keywords_{lang}.csv`;
- each `merged_into` is the keyword of a row that is `kept` or `excluded`.

They differ: find the row first. Then go on with `prompts/structure.md`.
