<div align="center">

# LLM Keywords Pipeline

**[English](README.md) · Русский · [Українська](README.uk.md)**

**Пайплайн для кластеризации ключей и проверки SEO-контента на русском и украинском языке.**

**Превращает сырой список ключей в SEO-группы, LLM-ready briefs и измеримые проверки текста: coverage, density, переспам, вода и тошнота.**

<p>
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="uv" src="https://img.shields.io/badge/package%20manager-uv-6E56CF?style=for-the-badge">
  <img alt="Ruff" src="https://img.shields.io/badge/lint-ruff-46A758?style=for-the-badge">
  <img alt="Pytest" src="https://img.shields.io/badge/tests-pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white">
  <img alt="NLP" src="https://img.shields.io/badge/NLP-RU%20%2F%20UK-0E9F6E?style=for-the-badge">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-111111?style=for-the-badge">
</p>

</div>

```bash
uv sync --frozen
uv run poe check
uv build
```

---

## Какую боль решает

SEO-специалист часто начинает с грязной выгрузки семантики: дубли, синонимы, смешанный
коммерческий и информационный intent, частотности, заметки по конкурентам и текст,
который нужно проверить на покрытие ключей.

Руками это работает только на маленьком объеме. На каталоге из десятков или сотен
категорий нужна повторяемая система:

- загрузить или импортировать список ключей;
- сгруппировать ключи в понятные SEO-кластеры;
- отделить primary, secondary, supporting и commercial keywords;
- использовать competitor research, если он подготовлен;
- написать или сгенерировать текст по кластеризованному brief;
- проверить готовый текст на покрытие ключей;
- найти переспам, лишнюю воду и тошноту до публикации.

Этот репозиторий упаковывает такой workflow в Python-проект.

---

## Основной workflow

### 1. Адаптация списка ключей в JSON

Workflow начинается с выгрузки ключей: CSV или структурированного списка семантики.
Этот сырой вход адаптируется в category JSON files, чтобы весь дальнейший pipeline
работал не с таблицами, а с одним понятным контрактом данных.

В проекте есть несколько путей такого handoff:

- raw category JSON, например `categories/{slug}/data/{slug}.json`: создаётся вне
  этого пакета (ни один модуль его не пишет), pipeline только читает его;
- кластеризованный clean JSON, например `categories/{slug}/data/{slug}_clean.json`;
- синхронизация master CSV в `_clean.json`.

D+E fallback pattern сначала берет `_clean.json`, потом raw parsed JSON, потом
(только RU) structure CSV из `[paths] semantics_csv` в `project.toml`. На практике
`_clean.json` становится главным рабочим артефактом для следующих этапов.

### 2. Кластеризация ключей

Ключи раскладываются по практическим SEO-ролям:

| Группа | Зачем нужна |
| --- | --- |
| `primary` | Главные запросы для H1, intro и основного intent страницы. |
| `secondary` | Смежные запросы, которые расширяют страницу без смены intent. |
| `supporting` | Long-tail и контекстные фразы для семантической глубины. |
| `commercial` | "Купить", "цена", "заказать" и похожие коммерческие модификаторы, часто для meta или commercial signals. |

Группы назначает LLM-агент; синхронизация CSV только кладёт новый ключ в `supporting`.

Утилиты synonym cleanup нормализуют близкие варианты, оставляют ключ из `primary`,
а если его нет, самый частотный, и убирают остальные дубли.

### 3. Подготовка research по категории

В полном workflow после кластеризации primary keyword, semantic groups,
entities, micro-intents и product insights использовались для генерации
`categories/{slug}/research/RESEARCH_PROMPT.md` под внешний web-research инструмент,
например Perplexity Deep Research или LLM agent с web search. Результат исследования
затем сохранялся в `categories/{slug}/research/RESEARCH_DATA.md`.

Этот файл не просто прикладывается к категории. Он становится brief для следующего
этапа: факты о продукте, структура конкурентов, intent пользователя, content gaps,
обязательные блоки, идеи для FAQ и риски, которые нужно учесть при написании SEO-текста.

Public package сохраняет этот stage как prompt и reference material. Внешние research
runners и generated research outputs намеренно вынесены за пределы репозитория.

### 4. Написание SEO-текста

Папка `prompts/` описывает prepare/produce/deliver flow для LLM-assisted writing:
прочитать кластеризованные ключи, определить primary keyword, учесть entity dictionary,
content rules и web research, затем подготовить или проверить текст.

### 5. Проверка готового текста

Валидаторы отвечают на главный вопрос: текст реально покрывает brief или только
выглядит как SEO-текст?

Точки входа:

| Команда | Что проверяет | Язык |
| --- | --- | --- |
| `uv run llm-keywords-check-seo <file.md> "<main_keyword>"` | Primary keyword в intro и H2, частота ключа. | По пути: путь, который начинается с `uk/categories/` или содержит `/uk/` → uk, иначе ru. |
| `uv run llm-keywords-density <file.md> --slug <slug> --with-keywords <slug>` | Плотность ключей (ключи из `--with-keywords`), stem-группы, category substrings, spam/warning thresholds. | `--lang ru\|uk`, по умолчанию ru. |
| `uv run llm-keywords-audit-brands <file.md>` | Blacklist брендов, упоминания городов, NER-сущности, AI fluff. Strict-фразы дают FAIL; любое попадание бренда, города, AI fluff или strict-фразы даёт exit 1; NER-сущности только информативны (без exit 1). Списки strict и AI fluff — по языку файла (из пути). | По пути, как check-seo. |
| `uv run llm-keywords-audit-water <file.md>` | Вода, классическая и академическая тошнота. | `--lang ru\|uk`, по умолчанию ru. |
| `uv run python -m llm_keywords_pipeline.validate.content <file.md> "<primary_keyword>" --with-analysis <slug>` | Структура H1/H2, primary keyword в H1 и intro, core и commercial coverage (ключи из `--with-analysis`; без него coverage проходит на нуле ключей), вода/тошнота, blacklist, длина, content standards, markdown lint, FAQ. | `--lang ru\|uk`, по умолчанию ru; blacklist проверяется на том же языке. |
| `uv run python -m llm_keywords_pipeline.validate.meta <meta.json> --keywords <_clean.json>` | Длина title и description, наличие H1 (FAIL), primary keyword (из `--keywords`; без него проверка пропускается), `[meta] required_phrases` (FAIL) и `recommended_phrases` (WARNING) из `project.toml`. | `--lang ru\|uk`, иначе ключ `"language"` в meta, иначе путь, иначе ru. |

Morphology-aware для русского и украинского (леммы pymorphy3): matching ключей в
check-seo, подсчёт ключей в density (ключи считаются по n-граммам лемм) и core coverage
в validate.content. Не morphology-aware: commercial coverage (exact match), category
substrings в density (ru и uk: `[density.category_substrings.<lang>]` в `project.toml`,
выбор по `--lang`) и stem-группы density для ru (Snowball; для uk группировка по лемме).
Вода и тошнота берут леммы natasha для ru и pymorphy3 для uk; метрики определены в разделе [Возможности](#возможности).

Markdown lint работает через pymarkdownlnt и возвращает `SKIPPED`, если пакет не
установлен. Ни один валидатор не проверяет грамматику и орфографию: это шаг LLM-вычитки
в [prompts/deliver.md](prompts/deliver.md).

---

## Почему это полезно

### Для SEO-специалиста

Проект превращает семантику в управляемый checklist: какие ключи брать в текст, какие
оставлять для meta, где не хватает coverage и где текст уже переоптимизирован.

### Для LLM-контента

LLM может быстро написать черновик, но пайплайн проверяет результат детерминированно:
ключи, структура, density, вода, тошнота и признаки SEO-спама.

### Для RU/UK каталогов

Проверки учитывают русский и украинский язык: tokenization, stopwords, stemming,
lemmatization и morphology-aware matching, а не только exact string match. Общий
токенизатор (`core/text`), water audit для украинского и matching лемм в check-seo,
density и coverage ключей (validate.content) оставляют слова с апострофом (`м'який`,
с `'`, `’` или `ʼ`; matching ключей понимает и `‘`) одним токеном и приводят апостроф к `'`. NER и
морфология natasha работают только для русского; для украинского audit-brands
пропускает NER, а water audit лемматизирует через pymorphy3.

---

## Возможности

| Блок | Что делает |
| --- | --- |
| Keyword JSON adaptation | Превращает master CSV в `_clean.json`, с которыми работает весь pipeline; читает raw category JSON, созданный вне пакета. |
| Keyword clustering | Хранит в `_clean.json` группы, назначенные LLM-агентом, и разделяет core и commercial intent. |
| Synonym cleanup | Находит near-duplicates и нормализует конкурирующие варианты ключей. |
| Research prompt workflow | Превращает clustered keywords/entities/product insights в research prompt contract; public docs сохраняют workflow `RESEARCH_PROMPT.md` → `RESEARCH_DATA.md` → brief. |
| Content validation | Проверяет H1, intro, headings, keyword coverage и языковые правила. |
| Density and spam | Считает ключи по n-граммам лемм (exact) и отдельным леммам (partial), плюс stem-группы и category substrings, против warning/spam thresholds. |
| Water and nausea | Считает воду (доля стоп-слов, калиброванная), классическую тошноту (корень из частоты самой частой леммы, кроме служебных слов), академическую тошноту (доля топ-леммы среди повторяющихся значимых лемм) и повтор лемм. |
| Generation | Генерирует meta artifacts и SQL exports. |
| Sync | Переносит master CSV в `_clean.json`, обновляет volumes, merge master keyword data (одна строка на категорию, тип и фразу; побеждает больший volume). |

---

## Структура проекта

```text
src/llm_keywords_pipeline/
  analyze/      анализ категории для LLM briefs, дубли ключей
  audit/        water, nausea и blacklist audits
  batch/        пакетный анализ и проверка RU-категорий
  core/         keyword matching, morphology, SEO rules, text utilities
  extract/      экспорт UK-текстов категорий в CSV
  generate/     meta и SQL export tools
  validate/     content, meta, heading, density и structure validators
  sync/         CSV/master-data synchronization в _clean.json
tests/          pytest suite и public fixtures
prompts/        intake/prepare/produce/deliver LLM workflow templates
docs/           architecture, testing, research-workflow и public-version notes
hooks/          git hooks: pre-commit и pre-push
scripts/        загрузка SQL в базу данных
archive/        старые разовые скрипты, только для справки
.github/        конфиг Dependabot
```

---

## Быстрый старт

Нужно: Python 3.12+ и [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/yastman/llm-keywords-pipeline.git
cd llm-keywords-pipeline

uv sync --frozen
git config core.hooksPath hooks
uv run poe check
```

`uv run poe check` запускает все проверки: lockfile, ruff (lint и format), ty и тесты с порогом coverage.

`git config core.hooksPath hooks` включает оба git hooks, один раз на clone:

- `hooks/pre-commit` запускает ruff (check и format) и file hygiene checks на staged files.
- `hooks/pre-push` запускает `poe check`.

Remote CI нет: эти hooks единственный gate.

`uv sync` ставит default groups `nlp`, `dev` и `test`. Группа `nlp`: pymorphy3 с
русским и украинским словарями, natasha, pymorphy2-dicts-ru, snowballstemmer и
pymarkdownlnt. Если словаря pymorphy3 для языка нет, лемматизация один раз выдаёт `RuntimeWarning` и откатывается на
русский stemming, так что украинские леммы будут неверными.

Запуск публичного fixture через packaged CLI:

```bash
uv run llm-keywords-audit-brands tests/fixtures/valid_content.md --json
```

Coverage:

```bash
uv run pytest --cov=src/llm_keywords_pipeline --cov-report=term-missing
```

Опциональный локальный database demo:

```bash
cp .env.example .env
docker compose up
```

Compose поднимает MariaDB и Adminer на localhost. Это локальный demo, не production
deployment recipe.

---

## Документация

| Документ | Что внутри |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Как LLM-агент ведёт workflow: раскладка данных, команды, валидаторы. |
| [Architecture](docs/architecture.md) | Package map, workflow boundaries и supported public surface. |
| [Testing](docs/testing.md) | Test tiers, default commands, local git hooks, data-required skips. |
| [Research Workflow](docs/research-workflow.md) | Как clustered keywords превращались в `RESEARCH_PROMPT.md`, `RESEARCH_DATA.md` и content brief. |
| [Public Version](docs/public-version.md) | Что включено, что исключено и зачем оставлены prompts. |
| [Prompt Templates](prompts/README.md) | Prepare/produce/deliver LLM workflow templates. |

---

## Публичная граница

Репозиторий сохраняет инженерную структуру, тесты, fixtures и prompt workflow.
Production datasets, generated reports и external LLM orchestration
намеренно исключены; data-layout dependent modules оставлены как reference
implementations для совместимых SEO-проектов.

---

## Лицензия

MIT. См. [LICENSE](LICENSE).

---

Сырой список ключей легко выгрузить. Этот проект превращает его в кластеризованную
SEO-работу, которую можно написать, проверить и улучшить.
