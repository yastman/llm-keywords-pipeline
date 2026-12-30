# PREPARE: keywords of one category

**Input:** `brief.md`, the keywords of the approved categories (`prompts/structure.md`), `{slug}` and
the category name.
**Output:** `{dir}/data/{slug}_clean.json` with the keywords in four groups.

Before you drop a keyword: `prompts/intake.md`, section Excluding keywords.

## 1. Get the keywords into the file

**The language has its own export** (the main path, Russian and Ukrainian alike): from its master
CSV (`AGENTS.md`, Workflow, step 3). Dry run first, then write:

```bash
uv run llm-keywords sync --lang {lang} --categories {slug}
uv run llm-keywords sync --lang {lang} --apply --categories {slug}
```

- The first sync of a language goes without `--categories`: every category gets its file, also one
  whose text comes later. After that name the categories whose rows you changed, with commas and no
  spaces: `--categories {slug},{slug}`.
- The CSV decides which keywords a file holds: an entry the CSV lacks is dropped, a new one
  lands in `supporting`.
- A second spelling of a key the CSV still has stays in the file: only an edit of the JSON
  removes it.
- The line `same keyword in 2 categories` names CSV rows with one key. They mean the same: choose the
  page by `prompts/structure.md`, section 3, delete the other row and sync both categories again.
  They ask for different goods («коробки для цукерок», «цукерки в коробках»): leave them.
- An empty `volume` cell means no data: the file gets `null`, also in place of a number,
  in every spelling of the key.
- An empty `use_in` cell keeps the file's value; to remove `use_in`, edit the JSON.
- `(new category)` in the output after the first sync: check the slug for a typo before `--apply`.
- A new file gets the slug as `name`: replace it with the category name.
- A category with no CSV rows is only reported; name it in `--categories` to clear it, before
  you run `llm-keywords merge`.

**The language has no export** (the extra path): translate and adapt the other language's
`_clean.json` into `{dir}/data/{slug}_clean.json`, same shape, with no sync.

- A translated keyword gets an empty volume, `"volume": null`, never the volume of its source:
  that number is the demand in the other language.
- From the source's `excluded` list, carry over entries with a reason of `brief.md`; one excluded
  for volume is a keyword again.

## 2. Group them

After the first sync every keyword is in `supporting`, the only group of the file. No command groups
them: edit the JSON by hand, add the other groups and move each keyword into one. Later syncs keep
your groups.

| Group | What goes there |
| --- | --- |
| `primary` | the main terms; the first entry is the main keyword of the page, chosen by `prompts/structure.md`, section 4 |
| `secondary` | related terms with the same intent |
| `supporting` | long-tail and context phrases |
| `commercial` | a phrase with any one of these: buy, price, order, «оптом», «недорогий», a city; each entry gets `"use_in": "meta_only"` |

Not `commercial`: the main keyword, a phrase that `Page rules` of the brief put into the text, and on
`home` the queries about the shop, «солодощі оптом».

Done when `primary` is not empty and `supporting` holds only what belongs there.

## Other keyword commands

They work on the files of `--lang` only (default: the only one in `[project] languages`, else
`ru`) and change them in place.

```bash
uv run llm-keywords merge --lang {lang} [--excel "$LLM_KEYWORDS_PROJECT_ROOT/sources/f.xlsx" ...]
uv run llm-keywords volumes --lang {lang}
uv run llm-keywords synonyms report --lang {lang}
uv run llm-keywords synonyms cleanup --lang {lang}   # after you checked the report
```

- `merge` rebuilds the master CSV from the `_clean.json` files, so it loses each row not yet in a
  file: an edit not synced, a category never synced. Sync them first.
- Rows that `--excel` adds get the category `uncategorized`, which `sync` skips: give
  each row you keep a real category.
- `volumes` writes the volumes of `key_all.csv` (`uk_key_all.csv` for `uk`) into the
  files. This volume export is a second file, not the keyword export in `sources/`, whose volumes are
  already in the master CSV: you need it only to refresh volumes later. It lies in the shop folder
  itself, not in `sources/`, with that name.
- The volume export is a CSV, as the service gave it: `prompts/clean.md`, section 1. Save an Excel file
  as CSV first.
- A volume cell holds a whole number, a dash or nothing: replace a range («1K – 10K») or a fraction
  with a whole number first.
- An empty volume cell or a dash means no data, and the keyword keeps its old volume: write `0` where
  the demand is zero.
- Its column names go into `[volumes]` of `project.toml` before each run, as in `prompts/clean.md`,
  section 1.
- Run `merge` after `volumes`, or the next sync writes the old CSV volumes back.
- `synonyms cleanup` moves near-duplicates (other word forms, word order, punctuation or
  prepositions such as «для», «від») from the groups to the `synonyms` list, in every category of
  the language. The main keyword stays in its place.
- Before it, check each `Move to synonyms` in the file that `report` names: it means the same as its
  `Keep`. All do: run `cleanup` and answer `yes`. One does not: move only the true duplicates by hand.
- After `cleanup` or a move by hand run `merge`, or the next sync puts them back into a group.
