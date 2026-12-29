# PREPARE: keywords of one category

**Input:** `brief.md`, the owner's keyword export, `{slug}` and the category name.
**Output:** `{dir}/data/{slug}_clean.json` with the keywords in four groups.

Drop a keyword only by a rule of `brief.md`, and record it: `prompts/intake.md`, section
Excluding keywords.

## 1. Get the keywords into the file

**Russian:** from the master CSV (`AGENTS.md`, Workflow, step 1). Dry run first, then write:

```bash
uv run python -m llm_keywords_pipeline.sync.semantics --categories {slug}
uv run python -m llm_keywords_pipeline.sync.semantics --apply --categories {slug}
```

- The CSV decides which keywords a file holds: an entry the CSV lacks is dropped, a new one
  lands in `supporting`.
- A second spelling of a key the CSV still has stays in the file: only an edit of the JSON
  removes it.
- An empty `use_in` cell keeps the file's value; to remove `use_in`, edit the JSON.
- A new file gets the slug as `name`: replace it with the category name.
- A category with no CSV rows is only reported; name it in `--categories` to clear it, before
  you run `sync.merge_master`.

**Ukrainian:** there is no CSV and no sync. Translate and adapt the Russian `_clean.json` into
`{dir}/data/{slug}_clean.json`, same shape.

## 2. Group them

Move each keyword into one group:

| Group | What goes there |
| --- | --- |
| `primary` | the main terms; the first entry is the main keyword of the page |
| `secondary` | related terms with the same intent |
| `supporting` | long-tail and context phrases |
| `commercial` | buy, price and order phrases, each with `"use_in": "meta_only"` |

Done when `primary` is not empty and `supporting` holds only what belongs there.

## Other keyword commands

They work on the Russian files only and change them in place.

```bash
uv run python -m llm_keywords_pipeline.sync.merge_master [--excel "$LLM_KEYWORDS_PROJECT_ROOT/f.xlsx" ...]
uv run python -m llm_keywords_pipeline.sync.update_volume
uv run python -m llm_keywords_pipeline.core.synonyms report
echo yes | uv run python -m llm_keywords_pipeline.core.synonyms cleanup   # after you read the report
```

- `sync.merge_master` rebuilds the master CSV from the `_clean.json` files. Sync pending CSV
  edits first: rows not yet in a file are lost.
- Rows that `--excel` adds get the category `uncategorized`, which `sync.semantics` skips: give
  each row you keep a real category.
- `sync.update_volume` writes the volumes of `key_all.csv` into the files. Run
  `sync.merge_master` after it, or the next sync writes the old CSV volumes back.
- `core.synonyms cleanup` removes near-duplicates, also those that differ in word order or a
  preposition. Run `sync.merge_master` after it, or the next sync adds them back.
