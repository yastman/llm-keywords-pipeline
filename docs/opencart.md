# OpenCart export

Optional last step: put finished texts and meta into the database of an OpenCart shop.

## Prepare

In `project.toml` set `[opencart]`, see `project.toml.example`.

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
uv run python -m llm_keywords_pipeline.generate.sql --lang ru   # RU: content_updates.sql
uv run python -m llm_keywords_pipeline.generate.sql --lang uk   # UK: content_updates_uk.sql
```

- The file appears in the shop folder.
- Exit 1 with "SQL сохранён" means the file is written without the listed slugs and fields.
- "Not exported" is expected in the one-category trial.
- "Left out of the SQL" names a mapped category with no text, or without a part of it or of its meta: the shop keeps its old value. Finish the files and rerun before the upload.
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
  the shop folder and list it in the `.gitignore` of that folder before the next commit there.
- A value already exported in the shell wins over `--env-file`: compare the host and database that
  the uploader prints first with those of the shop.
- The stock `oc_category_description` of OpenCart 3 is MyISAM, so the uploader's rollback undoes nothing: after an error correct the cause and upload the file again.
- MySQL does not count a row that already holds the same values, so a repeated upload prints 0 rows.
- 0 rows after a first upload: check the ids in the mapping and `language_ids`.

## Local demo database

```bash
cp .env.example .env
docker compose up
```

It starts MariaDB and Adminer on localhost with demo passwords.
