# OpenCart export

Optional last step: put finished texts and meta into the database of an OpenCart shop.
Other platforms need none of this; the files in the data folder are the result.

## Prepare

In `project.toml` set `[opencart]` (`table_prefix` and `language_ids`, see
`project.toml.example`). There is no default.

The table `<prefix>category_description` must have a `meta_h1` column: the SQL writes it, and
stock OpenCart 3 has none.

Take the category ids from the shop database and write
`$LLM_KEYWORDS_PROJECT_ROOT/data/opencart_mapping.json`. For the first upload list one category
only: the export covers every slug listed here, and the upload runs the whole file.

```json
{"slug_to_id": {"<slug>": 123}}
```

## Export

```bash
uv run python -m llm_keywords_pipeline.generate.sql             # RU: content_updates.sql
uv run python -m llm_keywords_pipeline.generate.sql --lang uk   # UK: content_updates_uk.sql
```

- The file appears in the data folder and covers only the slugs of the mapping.
- Exit 1 with "SQL сохранён" means the file is written without the listed slugs. In the one-category trial this is expected; after it, add their ids and rerun.
- `home` is not a category and has no id: once it has a text, it is always listed. Publish its text by hand.

## Upload

1. Back up the shop database.
2. Upload each exported file by its own name:

   ```bash
   uv run --env-file <file> python scripts/upload_to_db.py "$LLM_KEYWORDS_PROJECT_ROOT/content_updates.sql"      # RU
   uv run --env-file <file> python scripts/upload_to_db.py "$LLM_KEYWORDS_PROJECT_ROOT/content_updates_uk.sql"   # UK
   ```

3. Check the trial category in the shop.
4. Only then add the other ids to the mapping, rerun the export and upload again.

- The env file holds the `DB_HOST`, `DB_PORT` and `MYSQL_*` names of `.env.example`. Keep it in
  the data folder, outside the clone.
- The uploader does not load `.env` itself: without `--env-file` it uses the demo database.
- MySQL does not count a row that already holds the same values, so a repeated upload prints 0 rows.
- 0 rows after a first upload: check the ids in the mapping and `language_ids`.

## Local demo database

```bash
cp .env.example .env
docker compose up
```

It starts MariaDB and Adminer on localhost with demo passwords. Never use it for production.
