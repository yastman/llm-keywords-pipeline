# Prompts

The five steps an agent follows for a shop, in this order. `AGENTS.md` holds the data
layout, `docs/validators.md` the full table of checks.

| File | Once per |
| --- | --- |
| [intake.md](intake.md) | shop |
| [structure.md](structure.md) | shop, before the keywords are split by category |
| [prepare.md](prepare.md) | category and language |
| [produce.md](produce.md) | category and language |
| [deliver.md](deliver.md) | category and language |

## Placeholders

Replace them before you use a prompt:

| Placeholder | Russian | Ukrainian |
| --- | --- | --- |
| `{lang}` | `ru` | `uk` |
| `{dir}` | `$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}` | `$LLM_KEYWORDS_PROJECT_ROOT/uk/categories/{slug}` |

- `{slug}`: the category slug, the same in both languages; the home page uses `home`.
- `{main_keyword}`: the main keyword of that language, see [prepare.md](prepare.md#2-group-them).
