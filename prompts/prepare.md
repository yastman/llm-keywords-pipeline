# PREPARE Prompt — Category Initialization

> Public reference template. This file documents the category-initialization stage of an
> external LLM workflow. It is not directly executable from a fresh clone because it
> requires project category data and an LLM orchestrator.

**Purpose:** create the folder/data scaffold for one SEO category.
**Inputs:** `slug` and category `name`.
**Outputs:** category folders and keyword JSON.
**Required infrastructure:** compatible project data layout and external orchestration.

**Этап:** 1/3 (PREPARE)
**Задача:** Подготовить структуру и данные для категории

---

## Input Parameters

- `slug`: {slug}
- `name`: {name}

---

## Steps

### Step 1: Init Folders

Создать структуру категории:

```text
$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/
├── content/
├── meta/
└── data/
```

### Step 2: Keywords JSON

Ключи категории попадают в `{slug}_clean.json` из master CSV
(`$LLM_KEYWORDS_PROJECT_ROOT/data/ru_semantics_master.csv`; колонки и правила: `AGENTS.md`,
раздел Workflow). Сначала dry run, потом запись:

```bash
uv run python -m llm_keywords_pipeline.sync.semantics --categories {slug}
uv run python -m llm_keywords_pipeline.sync.semantics --apply --categories {slug}
```

**Output:** `$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/data/{slug}_clean.json`

В новом файле sync ставит в `name` slug: заменить на `{name}`.

### Step 3: Кластеризация

Sync кладёт новые ключи в `supporting`. Разложить их вручную по группам `primary`,
`secondary`, `supporting`, `commercial`; первый ключ `primary` — главный.

Ключ убирается только по правилу из `brief.md` (`prompts/intake.md`): каждый убранный ключ
записывается в `excluded` файла `_clean.json` с причиной, которая ссылается на бриф.
Дубли и сливаемые в кластер ключи сюда не относятся.

Без дублей density остаётся в коридоре 1.0-2.5% валидатора (ограничитель, не цель текста).

---

## Output Report

Вернуть краткий отчёт:

```
✅ PREPARE завершён для {slug}

Папка: $LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/
Keywords JSON: $LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/data/{slug}_clean.json

Keywords Stats:
- Main keyword: "{main_keyword}" (volume: {volume})
- Total keywords: {count}
- Total volume: {total_volume}

Следующий этап: PRODUCE
```

---

## Error Handling

### Если CSV не найден

```
❌ ERROR: CSV file not found
Path: $LLM_KEYWORDS_PROJECT_ROOT/data/ru_semantics_master.csv
Action: Write the master CSV first (AGENTS.md, Workflow, step 1)
```

---

## Success Criteria

- [ ] Папки созданы
- [ ] `$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/data/{slug}_clean.json` создан
- [ ] В `primary` есть главный ключ, остальные ключи разложены по группам
