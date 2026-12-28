# Prompts

The four steps an agent follows for a shop, in this order. `AGENTS.md` holds the data
layout and the full table of checks.

| File | Once per | Result |
| --- | --- | --- |
| [intake.md](intake.md) | shop | `brief.md` and `project.toml` |
| [prepare.md](prepare.md) | category and language | `{slug}_clean.json` with grouped keywords |
| [produce.md](produce.md) | category and language | text and meta |
| [deliver.md](deliver.md) | category and language | checked files and a report |

## Placeholders

Replace them before you use a prompt:

| Placeholder | Russian | Ukrainian |
| --- | --- | --- |
| `{lang}` | `ru` | `uk` |
| `{dir}` | `$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}` | `$LLM_KEYWORDS_PROJECT_ROOT/uk/categories/{slug}` |

- `{slug}`: the category slug, the same in both languages; the home page uses `home`.
- `{main_keyword}`: the first entry of `primary` in `{slug}_clean.json` of that language.
