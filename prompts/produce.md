# PRODUCE: text and meta of one page

**Input:** `{dir}/data/{slug}_clean.json`, `brief.md`, `{main_keyword}`.
**Output:** `{dir}/content/{slug}_{lang}.md` and `{dir}/meta/{slug}_meta.json`, both in the
language `{lang}`.

You are an experienced SEO copywriter for online shops. Write a text that does the jobs of
section Why the text exists, for this page only.

## 1. Context

1. **Keywords and brief.** No `_clean.json` yet: do `prompts/prepare.md` first. Then

   ```bash
   uv run python -m llm_keywords_pipeline.analyze.category {slug} --lang {lang}
   ```

   prints the keyword groups and the coverage target. The tone is `[niche] tone` of
   `project.toml`.
2. **Live web research**, required:
   - buyers' real questions: search `{main_keyword}` with "отзывы" / "відгуки" or "форум";
   - how the top 3 competitors build the page: `{main_keyword}` with "купить" / "купити";
   - new products or packings of the current year.

   Use it for the differences section and the FAQ.

## 2. Text

Create `{dir}/content/{slug}_{lang}.md`. The site shows it under the product grid: the buyer
sees the products first, and the text serves whoever scrolls past them.

**Why the text exists.** Each sentence does at least one of these jobs:

1. **Topic relevance** for the category's key cluster. Google ranks on the words of the
   page (the Body part of its T* signal, US v. Google exhibit PXR0356) and sets no
   minimum length.
2. **Help the buyer choose:** real attributes, how types differ, who each suits. A/B tests
   of 2026 gained clicks from such text and from an FAQ under the listing (seoClarity,
   SearchPilot); AI Overviews and AI Mode cite category pages for commercial queries.
3. **Internal links** to child and sibling categories.
4. **Unique to this page.** Google calls one block repeated across categories spam, and
   the 2026 core updates hit templated category text.

Terms (delivery, payment, registration, minimum order) live only on their own info pages,
linked from the home text. A category text carries no terms line and no link to those
pages.

**Structure (category):** this list alone defines the structure. An H3 divides
an H2 section that holds two or more independent types or groups of the product; these product
subsections are optional, the H3 questions of the FAQ are not. No heading level is skipped: H3
stands only under an H2, H4 only under an H3.

1. **H1:** the category name; it contains `main_keyword`.
2. **Opening paragraph:** its first sentence holds `main_keyword` and says what the
   section sells. A short clear opening is enough; `validate.content` fails only a missing
   one (no text before the next heading).
3. **H2 assortment:** the types and brands this category sells, each with real
   attributes from `brief.md` or the catalog (weight, packing: piece, box, display).
4. **H2 differences:** how the types differ and who each suits (buyer type, use,
   season).
5. **Links:** a Markdown link to each related category, inside the sentence that names it.
6. **H2 FAQ:** 3-4 questions about the product (choice, storage, shelf life, packing).
   Each question is an H3. Delivery and payment questions belong to the terms pages.

**Keywords** (`check-seo` and `validate.content` check them):

- `main_keyword` in H1, title and the first 150 characters of the text: missing there is a FAIL;
- the whole phrase at most 7 times in the text: more is a WARNING, over 10 times a FAIL. There
  is no minimum: do not repeat it for the count;
- an H2 names what the buyer finds under it, with `main_keyword` only where it reads naturally;
- secondary and supporting keys where their meaning fits. The coverage target that
  `analyze.category` prints helps to notice a missed topic, it is not a quota: below it, look
  at the missing keys, add a topic the buyer needs and leave out the rest;
- the `commercial` group (`use_in: meta_only`) stays out of the text: the full output of
  `validate.content` names each exact phrase found there, take it out.

**Home page text** (slug `home`): the same file shape (H1, opening paragraph, H2), with these rules:

- written for the store's main key cluster, the broadest keys of the whole catalog;
- the opening says explicitly what the store sells and how (wholesale, retail: by
  `brief.md`);
- every active catalog section, each with a link;
- who the store is for and what sets it apart, from sourced facts only;
- delivery, payment and registration: one line of links to their pages.

**Facts:** every fact in the text (brand, weight, packing, region) has a source in
`brief.md` or the catalog. An unconfirmed fact stays out of the text: add it to
`Open questions` in `brief.md` and name it in the hand-over as a question for the owner.
The delivered text is free of placeholders and markers such as `[ПІДТВЕРДИТИ]`.

**Length:** none is set. The text ends when the jobs above are done for this category.
The word count of `validate.content` is information and never changes the verdict.
Density, water and nausea limits of the validators are guardrails a finished text stays
inside, never a reason to add words.

**Style Rules:**

* **No Fluff:** Ban phrases like "в современном мире", "у сучасному світі".
* **Evergreen:** No exact prices (at most "от 100 грн" / "від 100 грн"), no dates.
* **Formatting:** Use bold for key terms, lists for readability.

## 3. Meta

Create `{dir}/meta/{slug}_meta.json` in the shape `validate.meta` reads:

```json
{"h1": "...", "meta": {"title": "...", "description": "..."}}
```

* `h1`: the same as in the Markdown.
* `title`: 30-60 chars including the ` | {brand}` suffix (`[project] brand` of `project.toml`;
  no brand, no suffix). Contains the main keyword. A colon is a FAIL; words such as «быстро»,
  «швидко», «качественный», «якісний», «лучшие цены», «найкращі ціни» give a WARNING.
* `description`: 100-160 chars. Contains the main keyword; states only facts of `brief.md`.
* Client phrases of `project.toml` for the language: `[meta] required_phrases` (FAIL when
  missing) and `recommended_phrases` (WARNING). None listed, none needed.

## 4. Check and fix

Run `uv run llm-keywords check {slug} --lang {lang}`, fix the text and the meta, and run it again:
`prompts/deliver.md`. The hand-over rules for a WARNING you keep are there too.

Before you hand the page to that step:

* [ ] H1 is the same in the Markdown and in the meta.
* [ ] Every structure item above is present, links included.
* [ ] Category: no terms line and no link to a terms page. Home: one line of links to them.
* [ ] No placeholder or marker; each unconfirmed fact is an owner question in `brief.md`.
