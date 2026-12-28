# DELIVER Prompt — Validation & Hand-over

> Public reference template. This file documents the validation stage of an external LLM
> workflow. It is not directly executable from a fresh clone because it expects generated
> category artifacts and an LLM orchestrator.

**Purpose:** validate generated content and hand it over.
**Inputs:** `slug`, `main_keyword`, generated content Markdown, meta JSON, and `_clean.json`.
**Outputs:** validated files under the data root and a report to the orchestrator.
**Required infrastructure:** compatible category data layout, validation modules, and
external orchestration.

**Этап:** 3/3 (DELIVER)
**Задача:** Провалидировать контент и сдать его

**Adaptive Thresholds:**

> **Note:** These are the thresholds enforced by `validate/density.py`
> (`SPAM_THRESHOLD`, `WARNING_THRESHOLD`, `OPTIMAL_RANGE`), the same for any keyword count.
> The values in the code are the ground truth for the validator.

| Density Spam | Density Warning | Density Optimal |
|--------------|-----------------|-----------------|
| >3.0% | >2.5% | 1.0-2.5% |

---

## Input Parameters

- `slug`: {slug}
- `main_keyword`: {main_keyword}
- `content_ru`: `$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/content/{slug}_ru.md`
- `meta`: `$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/meta/{slug}_meta.json`
- `keywords`: `$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/data/{slug}_clean.json`

---

## Steps

### Step 1: Run Quality Checks (6 валидаторов + вычитка)

Запустить все шесть валидаторов из корня репозитория и записать exit code каждого:

```bash
uv run llm-keywords-check-seo \
  "$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/content/{slug}_ru.md" "{main_keyword}"

uv run llm-keywords-density \
  "$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/content/{slug}_ru.md" \
  --slug {slug} --with-keywords {slug}

uv run llm-keywords-audit-brands \
  "$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/content/{slug}_ru.md"

uv run llm-keywords-audit-water \
  "$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/content/{slug}_ru.md"

uv run python -m llm_keywords_pipeline.validate.content \
  "$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/content/{slug}_ru.md" \
  "{main_keyword}" --with-analysis {slug}

uv run python -m llm_keywords_pipeline.validate.meta \
  "$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/meta/{slug}_meta.json" \
  --keywords "$LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/data/{slug}_clean.json"
```

`--with-analysis`, `--keywords` и `--with-keywords` обязательны: без источника ключей
coverage и проверка главного ключа в meta проходят на нуле ключей, а `density` не считает
плотность главного ключа. Если в выводе есть `Could not load analysis`,
`Cannot load keywords file` или `Файл ключей не найден`, проверка не засчитана, даже при PASS.

Значения exit codes: `AGENTS.md`, раздел Validators.

**Что проверить:**

Диапазоны ниже — ограничители валидаторов: готовый текст остаётся внутри них, но слова
ради них не добавляются. Цели по длине или числу знаков нет.

1. **Структура** (`check-seo`, `validate.content` и чтение глазами)
   - Разделы по `prompts/produce.md`: ассортимент, различия и кому подходит, ссылки на
     соседние категории, FAQ из 3-4 вопросов о товаре (для главной — её правила там же)
   - H1 = название категории и содержит главный keyword
   - Категория: ни строки об условиях (доставка, оплата, регистрация, минимальный
     заказ), ни ссылки на их страницы; ссылки на них — только на главной
   - Нет маркеров вроде `[ПІДТВЕРДИТИ]`; каждый неподтверждённый факт есть в
     `Open questions` в `brief.md` и в отчёте как вопрос владельцу

2. **LLM Proofreading (вычитка; валидатор грамматику не проверяет)**
   - Перечитай текст целиком и исправь сам:
   - Орфография и опечатки
   - Согласование (род, число, падеж)
   - Пунктуация
   - Synonym rotation (max 2 повтора/параграф): тоже вычиткой

3. **Water/Nausea** (`audit-water`)
   - Water: 40-65%
   - Classic Nausea: ≤3.5
   - Academic Nausea (доля топ-леммы среди повторяющихся значимых лемм): 7-9.5%

4. **Keyword Density** (`density`)
   - Main keyword: 1.0-2.5% (warning >2.5%, spam >3.0%)
   - Смотреть строку `{main_keyword}` в таблице `Target Keywords Check`: это плотность всей
     фразы, а stem-группа считает и слова вне её
   - Exit code считается по отдельным словам и stem-группам, не по этой строке: сверить её
     с диапазоном отдельно
   - Равномерное распределение (не кластеры): вычиткой

5. **NER & Blacklist** (`audit-brands`)
   - Нет запрещённых AI-fluff фраз
   - Нет брендов конкурентов (`[blacklist] brands` в `project.toml`)
   - Нет брендов, которых нет в каталоге: вычиткой

6. **Meta** (`validate.meta`)
   - Длина title и description, главный keyword, фразы `[meta]` из `project.toml`

### Step 2: Fix Issues

Если валидатор вышел не с 0, вывел WARNING или главный ключ вне диапазона density:

1. Определить проблемные секции по выводу валидатора
2. Исправить контент
3. Перезапустить Step 1 целиком

WARNING и LOW главного ключа можно оставить, только назвав их и причину в отчёте. FAIL,
BLOCKER и SPAM исправляются до сдачи.

**Типичные ошибки:**

| Ошибка | Fix |
|--------|-----|
| Water >70% | Убрать вводные слова, сократить параграфы |
| Nausea >4.0 | Synonym rotation, разнообразить предложения |
| Density <1.0% у главного ключа (LOW) | Заменить синоним главным keyword в H2 или тексте, не добавляя текст |
| Competitor found | Убрать бренд или заменить названием вида товара |

### Step 3: Hand Over

Файлы остаются на своих местах в data root; в git они не попадают.

---

## Output Report

Вернуть Orchestrator. «All checks passed» — только если все шесть валидаторов вышли с 0 и
`audit-water` не вывел WARNING (на WARNING он тоже выходит с 0), а главный ключ в диапазоне
density; иначе перечислить каждый оставленный WARNING и LOW с причиной.

```
✅ DELIVER завершён для {slug}

Validation: All checks passed (6 of 6)
- check-seo: {verdict}
- density: {verdict}
- audit-brands: {verdict}
- audit-water: {verdict}
- validate.content: {verdict}
- validate.meta: {verdict}
Proofreading: done

Files:
- $LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/content/{slug}_ru.md
- $LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/meta/{slug}_meta.json

Metrics:
- Density: "{main_keyword}" {density}% (target: 1.0-2.5%)
- Water: {water}% (target: 40-65%)
- Classic Nausea: {nausea} (target: ≤3.5)
- Academic Nausea: {academic}% (target: 7-9.5%)

Warnings left: {validator, message, reason; or none}
Owner questions: {list or none}
```

---

## Error Handling

### Если валидация провалена

Провал — это FAIL, BLOCKER или SPAM. Названный WARNING сдаче не мешает.

```
❌ VALIDATION FAILED

Failed checks:
- audit-water: Classic Nausea 4.2 (target: ≤3.5, BLOCKER >4.0), exit 1

Action Required:
1. Apply synonym rotation to the most frequent word
2. Re-run Step 1

Do not hand over.
```

### Если файлы не найдены

```
❌ ERROR: Content files not found
Missing:
- $LLM_KEYWORDS_PROJECT_ROOT/categories/{slug}/content/{slug}_ru.md

Action: Run PRODUCE first
```

---

## Success Criteria

- [ ] Все шесть валидаторов запущены с источником ключей, exit code каждого записан
- [ ] Каждый вышел с 0 или его WARNING назван в отчёте с причиной
- [ ] Вычитка сделана
- [ ] Отчёт содержит вердикты, метрики и вопросы владельцу
