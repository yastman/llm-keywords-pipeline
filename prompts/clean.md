# CLEAN: keyword cleanup before the category structure

Step 1 of the workflow in `AGENTS.md`, once per keyword export. The command merges what it can prove;
you decide the rest by the rules below.

**Input:** `brief.md` and the keyword export of each language, a file in `sources/`. No export: go on
with `prompts/structure.md`.
**Output:** in `$LLM_KEYWORDS_PROJECT_ROOT/`, for each export:

- `clean_keywords_{lang}.csv`: every row of the export with the status `kept`, `merged` or `excluded`;
- `structure_keywords_{lang}.csv`: so far only the `excluded` rows, each with its reason. The reason
  stands nowhere else.

The status records this step alone: once the row has its place by `prompts/structure.md`, section 3, an
answer of the owner changes the place, never the status.

**Done when:** you have read every merge and every `kept` row, and the counts of section 4 match.

## 1. Run the command

```bash
uv run llm-keywords clean "$LLM_KEYWORDS_PROJECT_ROOT/sources/keywords.csv" --lang {lang} \
  --output "$LLM_KEYWORDS_PROJECT_ROOT/clean_keywords_{lang}.csv"
```

- Pass the export as the service gave it: `.xlsx`, or CSV in UTF-8 or UTF-16 with commas, semicolons or
  tabs, also with lines of the report above the column names, as Google Ads writes it.
- Of an Excel file only the first sheet is read. The output names another sheet with rows: they are
  keywords too.
- Sheets of one language: put their rows into one file before you run the command.
- An error names a line of the CSV or a row of the sheet: correct it in a copy of the export.
- Before each run set `[volumes]` in `project.toml`, one pair for all files, to the columns of that export.
- Run it for the exports of all languages first: section 3 moves rows between their files.
- The two files of an earlier export: check that the shop's git has them committed, then delete them.
  The command replaces no file.
- Edit the result file, never the export.

## 2. Check the merges

The command merges case, spaces, punctuation, apostrophes, word order and word forms. It skips only the
prepositions of `PREPOSITIONS` in `core/duplicate_key.py`, in a keyword with «без» only those before it; any
other one keeps two keywords apart. So read the list `Merged:` line by line: do both keywords ask for the same goods?

- **False merge:** «коробки для цукерок» (boxes) under «цукерки в коробках» (sweets). Undo it in the
  row of the wrong keyword: `status` `kept`, `merged_into` empty.
- Several rows left the same group and mean the same («коробки для цукерок», «коробка для цукерок»):
  only the one with the highest volume is `kept`, the others are `merged` into it.
- **Missed merge:** find such pairs among the `kept` rows, merge the lower volume into the higher:
  - another word order with «без»: «без цукру цукерки» and «цукерки без цукру»;
  - a preposition the command compares: «коробка до свята» and «коробка для свята»;
  - «оптовий» or «оптовый» for «оптом»: «оптові цукерки» and «цукерки оптом»;
  - the same amount in other units or words: «цукерки 1000 г» and «цукерки 1 кг», «палатка для двоих»
    and «палатка 2 местная»;
  - one name in two alphabets: «маршмелоу оптом» and «marshmallow оптом»;
  - forms of a word the dictionary does not know: «кейкпопс» and «кейкпопси»;
  - an adjective for «для» with its noun: «святкові цукерки» and «цукерки для свята».
- **No merge:** another name of the same goods, «льодяники» and «карамель на паличці». Both stay
  `kept`, one page takes both.
- **Kept spelling with a stray sign, capitals or extra spaces** («Цукерки  оптом!»): a tidy spelling
  merged into it changes places with it and is `kept`, also with less volume. No such row: correct the
  `keyword` cell, the volume stays.

To merge a row by hand: `status` `merged`, `merged_into` the keyword of the row that stays, exactly as
written there. Volumes are never added up. After each change `merged_into` of the whole group names a
row that is not `merged` itself.

## 3. Decide on each kept row

Read all `kept` rows, not only the marked ones: the command guesses no typos and marks a foreign word
only by its letters, so «сахар оптом» in a `uk` list has no mark.

The first line that applies decides:

| Row | Do |
| --- | --- |
| Other language, no word misspelled there: «конфеты оптом», «сахар» in a `uk` list; also English | Move it, see below |
| Typo: «цукерки опотм»; a Russian word in a Ukrainian keyword or spelling: «конфети подарункові», also one that passes for a Ukrainian word: «розкладушка» for «розкладачка» | Merge into the correct spelling, also when the typo has more volume. No such row: correct the `keyword` cell, then go on down the table. Not sure it is an error: ask, see below |
| Informational («цукерки рецепт», «цукерки картинки»), irrelevant («іграшки оптом»), goods the shop does not have («зефір»), a service or used goods `brief.md` does not offer («ремонт вітрин») | Nothing, no question here, also when `Keyword rules` lists it: it stays `kept`, its place is chosen by `prompts/structure.md`, section 3 |
| Another brand | `Assortment` lists the brands without it, or `Bans` has it: exclude, no question |
| Retail, wholesale or a city: «цукерки роздріб» | The brief says the shop does not sell that way or there: exclude |
| Any other that `Keyword rules` or `Bans` drops: «цукерки від виробника» | Exclude |
| Two categories in one keyword: «цукерки та печиво оптом» | Nothing: it stays one `kept` row, `prompts/structure.md`, section 3, chooses its page |
| Mark `different_volumes` | Nothing: the row section 2 left `kept` stays |

The brief is silent on the languages, the brands, the way of selling or the city, an open question there
decides the row, or you are not sure of its kind: ask, neither exclude nor move.

**Exclude:** only by `brief.md`.

1. `status` `excluded`. The rows merged into it stay `merged`.
2. Add the row to `structure_keywords_{lang}.csv`, columns by `prompts/structure.md`, section 3, with
   the place `excluded`; `category` stays empty until that step. The reason cites the brief:
   `brief: wholesale only`.

**Move** from this list, `{lang}`, to the list of the other language, `{other}`:

1. Exclude the row here with the place `excluded` and the reason `moved to {other}`.
2. Add it at the end of `clean_keywords_{other}.csv` with its volume, the status `kept` and the mark
   `moved_from_{lang}`, then decide on it there. That list has a keyword with the same meaning: add
   nothing.

- Example, from `uk` to `ru`: `moved to ru`, `clean_keywords_ru.csv`, `moved_from_uk`.
- The confirmed `Languages` of the brief lack the language: exclude by that rule, no move. So English words
  («candy shop»); a name in Latin letters is no other language: «marshmallow оптом», section 2.
- The shop has `{other}` but no export of it: ask what to do with these keywords.

**Ask:** one question per kind with its keywords, not one per keyword; when to send them:
`prompts/intake.md`, section 2.

- Write each question into `Open questions` of `brief.md`; its rows stay `kept`, and
  `prompts/structure.md`, section 3, gives them the place `pending`.
- Write the answer down by `prompts/intake.md`, section 3, then decide on its rows.

## 4. Reconcile

Count with a command, for each file:

- `kept` + `merged` + `excluded` = `Rows with a keyword` in the output of the command + the rows marked
  `moved_from_…`;
- the `excluded` rows = the rows of `structure_keywords_{lang}.csv`;
- each `merged_into` is the keyword of a row that is `kept` or `excluded`.

They differ: find the row first. Then go on with `prompts/structure.md`.
