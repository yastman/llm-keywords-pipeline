# INTAKE: client brief before keyword filtering

Step 0 of the workflow in `AGENTS.md`, once per shop. Collect the facts about the shop that decide
which keywords stay and what a text may claim, before any keyword is grouped or dropped.

**Output:** `$LLM_KEYWORDS_PROJECT_ROOT/brief.md` and the `project.toml` keys listed in
Output below.
**Done when:** every question below has an answer with a source in `brief.md` or sits
under `Open questions`, and every collected item below is filled or marked unavailable.

A fact counts only with its source: the owner's words with a date, a site URL, or a file
path. Texts and keyword choices may rely only on sourced facts; an open question means
the keyword or the claim stays out until the owner answers.

## 1. Collect without asking

Gather these first, so the questions to the owner cover only what the site cannot tell.

- **Categories:** each category of the site with its URL and product count; empty and
  near-empty categories marked. None on the site yet: write that. Which categories to keep or
  create is decided later, by `prompts/structure.md`.
- **Info pages:** about, delivery, payment, terms, contacts. Copy the facts they state:
  addresses, warehouses, pickup points, min order, payment and delivery terms, who may buy.
- **Current meta:** title, description and H1 of the home page and each category, so new
  texts keep what is true and replace what is not.
- **Brands:** brands the catalog actually lists.
- **Client documents:** price lists, answers of the sales team, contracts, earlier briefs and
  keyword exports. They lie in `sources/` of the shop folder; no command reads that folder by
  itself, so copy a fact you need into `brief.md`. One exception to the place: a separate volume
  export goes to the shop folder itself as `key_all.csv` (RU) or `uk_key_all.csv` (UK), see
  `prompts/prepare.md`, section Other keyword commands.

A page that needs a login or returns an error: record it as unavailable, with the URL.

## 2. Ask the owner

Send only questions the collected facts leave open; quote what the site says and ask to
confirm it where it is ambiguous. Do not wait for the answers: write the questions into
`Open questions` and go on. All of them, those of the cleanup too, go to the owner in one message with
the proposal of `prompts/structure.md`; with no proposal, at the end of its section 3.
Each answer decides keywords or text:

| Question | Decides |
| --- | --- |
| Business type: producer, official distributor, importer, reseller, retailer? | «від виробника» / «от производителя» only for a producer; «офіційний дистриб'ютор» only with the owner's confirmation |
| Wholesale, retail or both? | Keep or drop «опт», «роздріб», «купити 1 шт» keys; `[meta] title_tail`, the ending of the drafted titles; `[meta]` phrases, only if the owner requires a wording |
| Who buys: legal entities, ФОП, private persons; is registration needed to see prices or order? | Keys like «для магазину», «для ФОП» |
| Regions served, warehouses, pickup points, delivery carriers? | City keys only where a warehouse or pickup point is confirmed; «доставка по Україні» only if confirmed |
| Min order, payment methods, deferral, prices shown to guests? | Keys with «мінімальне замовлення», «відтермінування», «ціна» |
| Assortment: which categories and brands are sold; which competitor brands are never named? | Trademark keys only for brands the shop sells; `[blacklist] brands` |
| Phrases the owner bans or requires? | Required in the description: `[meta] required_phrases` (FAIL when missing), `recommended_phrases` (WARNING); none required: leave both unset. Banned: section Bans below |
| Languages, and which is primary? | `[project] languages`, a single one is the default of `--lang`, except in `validate.uniqueness` and `validate.meta` (`docs/validators.md`); which texts come first |
| Which languages have their own keyword export? | The path of each language in `prompts/prepare.md`, section 1 |
| Tone and audience of the texts? | Section `Tone and audience` of `brief.md` |
| Rules for the pages: form of title and H1, what every text has? | Section `Page rules` of `brief.md` |

## 3. Output

`$LLM_KEYWORDS_PROJECT_ROOT/brief.md` is the one document about the shop, one fact per line with
its source. Keep the headings as they stand here, in English; `Bans` and `Open questions` are fixed
names, so nothing but bans and open questions goes there: `validate.sources` takes no fact from
these two sections. It also knows them as `Заборони` and `Відкриті питання` (UK), `Запреты` and
`Открытые вопросы` (RU); under any other name their lines count as facts.

```markdown
# Brief: SweetBox
Site: https://shop.example. Collected: 2026-11-17.

## Facts
- Тип бізнесу: офіційний дистриб'ютор X. Source: owner, 2026-11-17, «...».
- Мін. замовлення: 3000 грн. Source: https://shop.example/oplata
- Самовивіз: Київ, вул. ... Source: https://shop.example/contacts

## Languages
- uk first, then ru; own keyword export: uk. Source: owner, 2026-11-17.

## Categories
Source: https://shop.example, 2026-11-17. Approved: owner, 2026-11-19, «...», structure.md.

| Category | Slug | Parent | URL | Products | Status |
| --- | --- | --- | --- | --- | --- |
| Головна | home | - | https://shop.example/ | 72 | on the site |
| Шоколадні цукерки | shokoladni-tsukerky | - | https://shop.example/shokoladni-tsukerky | 42 | on the site |
| Подарункові набори | podarunkovi-nabory | - | - | 18 | not on the site yet |

## Assortment
- Бренди: X, Y. Source: https://shop.example/brands
- Льодяники X: 1 шт 15 г, блок 48 шт, термін 12 місяців / 12 месяцев. Source: sources/price.xlsx

## Tone and audience
- Для закупників магазинів, на «ви», без жартів. Source: owner, 2026-11-17.

## Page rules
- H1 is the category name with «оптом». Source: owner, 2026-11-17.

## Required wording
- «гуртом і вроздріб» in each description. Source: owner, 2026-11-17.

## Bans
- Never name the brand Z. Source: owner, 2026-11-17.

## Keyword rules
- Drop city keys except Київ (pickup point confirmed above).
- Drop «від виробника» keys (not a producer).
- Drop, no category sells them: «іграшки оптом», «паперові пакети».

## Open questions
- Deferral for new clients? Asked 2026-11-17. Owner, 2026-11-19: «не знаю, не вигадуйте».
```

Write a fact in the language of the texts, its number with the unit as the page will write it:
`validate.sources` finds no source for «1 шт» in "1 piece". With two languages, give the unit in both
where the words differ.

**Answers.** An answer replaces its question: the fact goes into its section, with the source `owner`,
the date and the words. Answers that came as a file: copy it into `sources/`, the source is its path.
«I don't know, do not invent» is no answer: the question stays, with these words and the date, its
keywords stay `pending`, and no text mentions the subject.

**Categories.** The intake lists what the site has, the home page included. The line `Approved` and the
categories not yet on the site come only after the owner's answer in `prompts/structure.md`. A URL cell
holds one address, of the primary language; how the other language changes it is a line of `Facts`.

**Bans.** Each ban stands in `brief.md`. Repeat it in `project.toml` only where a command can
check it:

| Ban | Key | What the check does |
| --- | --- | --- |
| A brand or any phrase («найкраща ціна») on every page | `[blacklist] brands`, for phrases too | WARNING; finds only the exact form, so list each inflected form |
| A topic of one category | `[structure.l2_forbidden]`, lowercase regexes per slug | FAIL; reads the text and the keywords |
| City names | `[blacklist] cities`, on when unset | WARNING; only the large cities listed in `audit/ner_brands.py` |

- `[blacklist]` checks the text and the title, description and H1 of the meta.
- It finds a city and a built-in strict phrase including recognized inflections, a brand only as listed.
- `[structure.l2_forbidden]` does not read the meta.
- A ban with no key has no check at all: the review of `prompts/deliver.md` compares the page with
  every ban.

`project.toml` keys the brief fills (shape and comments: `project.toml.example`): those the
question table names, and

- `[project] brand`, `site`
- `[blacklist] cities` (false only when the texts will name a confirmed warehouse or pickup
  city), `phrases_allow` (required phrases the strict-phrase audit would flag; it turns their
  check off)

## 4. Excluding keywords

Drop a keyword only by a rule of `brief.md`; until the owner approves the categories, a drop is only
a row of `structure_keywords_{lang}.csv` (`prompts/clean.md`, `prompts/structure.md`). It goes out of
`$LLM_KEYWORDS_PROJECT_ROOT/data/{lang}_semantics_master.csv` (a key left there
comes back into `supporting` on the next sync) and into a top-level `excluded`
list of the category's `_clean.json` with a reason that cites the brief; no such file yet: add the
list after the first sync has made it. A language with translated keywords has no CSV to sync:
remove the keyword from the groups of its file by hand.

```json
"excluded": [
  {"keyword": "цукерки від виробника", "volume": 90, "reason": "brief: not a producer"}
]
```

A keyword that fits no approved category (place `none` in `prompts/structure.md`) has no
`_clean.json`: leave it out of the master CSV and, once the categories are approved, list it in
`brief.md` under `Keyword rules`, one line per actual reason, without volumes. Sync does not apply
that list. The category `uncategorized` is no place for it: `sync` skips such a row and the next `merge`
deletes it.

Sync keeps top-level keys it does not own, and no command reads `excluded`, so the list
stays as written. An Excel import can add an excluded key back to the master CSV: delete its row.
The import command and what to sync before it: `prompts/prepare.md`, section Other keyword
commands.
