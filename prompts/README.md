# Prompts — Workflow Templates

Prompt templates for the LLM-driven content workflow: a client intake, then 3 stages.
Most templates are in Russian because the primary target content is in Russian.

**Note:** These prompts depend on external infrastructure (an LLM orchestrator, seed
data sources, and a `categories/` data directory). They are preserved as public
reference templates and are not directly runnable from a fresh clone.

These files are included to show the staged content workflow behind the pipeline. They
are not required for running the public test suite.

## Structure

| File                          | Stage     | Description                         |
| ----------------------------- | --------- | ----------------------------------- |
| **[intake.md](intake.md)**     | INTAKE    | Client brief: brief.md + project.toml |
| **[prepare.md](prepare.md)**   | PREPARE   | Category init: folders, keywords     |
| **[produce.md](produce.md)**   | PRODUCE   | Category/home text (RU) + meta       |
| **[deliver.md](deliver.md)**   | DELIVER   | Validation + hand-over               |

## Workflow

```
Orchestrator
    ├──→ INTAKE   → brief.md + project.toml
    ├──→ PREPARE  → Folders + JSON
    ├──→ PRODUCE  → Content + Meta
    └──→ DELIVER  → Validation + hand-over
```

## Parameters

Replace the `{...}` placeholders with actual values before using a template:

- `intake.md`: none.
- `prepare.md`: `{slug}`, `{name}`.
- `produce.md`, `deliver.md`: `{slug}`, `{main_keyword}`.

## Limitations

- A template names a pipeline module by its short name (e.g. `validate.content`); run it as
  `uv run python -m llm_keywords_pipeline.validate.content`.
