# PRODUCE: text and meta of one page

**Input:** `{dir}/data/{slug}_clean.json`, `brief.md`, `{main_keyword}`.
**Output:** `{dir}/content/{slug}_{lang}.md` and `{dir}/meta/{slug}_meta.json`, both in the
language `{lang}`.

You are an experienced SEO copywriter for online shops. Write a text that does the jobs of
section Why the text exists, for this page only. A rule of `brief.md`, a ban or a prescribed form,
wins over this file, but not over a check (`AGENTS.md`, section Shops).

## 1. Context

1. **Keywords and brief.** No `_clean.json` yet: do `prompts/prepare.md` first. Then

   ```bash
   uv run llm-keywords brief {slug} --lang {lang}
   ```

   prints the keyword groups and the coverage target. The tone is in `brief.md`, section
   `Tone and audience`.
2. **Web research, only for a gap:** the keywords and `brief.md` do not tell how the types
   differ or what buyers ask. Search for that gap alone, for example `{main_keyword}` with
   "отзывы" / "відгуки" or "форум". No gap: write at once.

## 2. Text

Create `{dir}/content/{slug}_{lang}.md`. The site shows it under the product grid: the buyer
sees the products first, and the text serves whoever scrolls past them.

**Why the text exists.** Each sentence does at least one of these jobs:

1. **Topic relevance** for the category's key cluster. Google ranks on the words of the
   page (the Body part of its T* signal, US v. Google exhibit PXR0356) and sets no
   minimum length.
2. **Help the buyer choose:** which attribute of the product changes the choice, and for
   whom. A/B tests of 2026 gained clicks from such text and from an FAQ under the listing
   (seoClarity, SearchPilot).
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

1. **H1:** the category name if it holds `main_keyword`; else `main_keyword`, the name's other
   words in the first H2. Another case, number or word order counts, as in the checks: «Наборы
   шоколадных конфет» holds «шоколадные конфеты», «Конфеты из шоколада» does not.
2. **Opening paragraph:** its first sentence holds `main_keyword` and says what the
   section sells. A short clear opening is enough.
3. **H2 assortment:** the types and brands this category sells, each with real
   attributes (weight, packing: piece, box, display).
4. **H2 differences:** the attribute that changes the choice, what it changes and for whom
   (buyer type, use, season), as far as Facts below allow; no source: only the values side by side.
5. **Links:** a Markdown link to each related category, inside the sentence that names it. Only to
   one with a URL in `brief.md`, section `Categories`, and no redirect waiting there; name any other
   without a link.
   `llm-keywords check` does not find a wrong one, `llm-keywords links` does: `prompts/deliver.md`.
6. **H2 FAQ:** only product questions (choice, storage, shelf life, packing) that the text
   has not answered and whose answer has a source. There is no minimum; with none, leave the
   section out. Each question is an H3.

**Keywords:**

- `main_keyword` in H1, title and the first 150 characters of the text: missing there is a FAIL;
- the whole phrase at most 7 times, tables included: more is a WARNING, over 10 times a FAIL. There
  is no minimum: do not repeat it for the count;
- a phrase, word, stem group or `primary` substring more than 7 times and over 3.0% of the words is a
  FAIL (in a text under 267 words the 8th use already fails). No limit of their own: function words,
  words of one or two characters, table cells. Substrings: `[density.category_substrings]`;
- an H2 names what the buyer finds under it, with `main_keyword` only where it reads naturally;
- secondary and supporting keys where their meaning fits. The coverage target that
  `llm-keywords brief` prints helps to notice a missed topic, it is not a quota: below it, look
  at the missing keys, add a topic the buyer needs and leave out the rest;
- the `commercial` group and any `use_in: meta_only` key stay out of the text: take out each
  phrase `llm-keywords check` names.

**Home page text** (slug `home`): the same file shape (H1, opening paragraph, H2), with these rules:

- written for the queries about the shop as a whole, the slug `home` of `prompts/structure.md`;
- the opening says explicitly what the store sells and how (wholesale, retail: by
  `brief.md`);
- every active catalog section, each with a link by item 5 above;
- who the store is for and what sets it apart, from sourced facts only;
- delivery, payment and registration: one line of links to their pages.

**Facts:** every fact in the text and the meta (brand, weight, packing, region) stands in
`brief.md` with its source. A fact from the catalog or the web is first written there, with its
URL or file path. A fact with no source is taken out: add it to `Open questions` in `brief.md`
and name it in the hand-over as a question for the owner.
A flavouring is not the ingredient it is named after, the unit of sale is the one the shop sells,
and a claim about buyers' behaviour needs a source.
The delivered text is free of placeholders and markers such as `[ПІДТВЕРДИТИ]`.

- **A keyword is demand, not a source:** «стакани для еспресо» in the export does not let the text say
  that a cup is «під еспресо».
- **Advice, a comparison and a conclusion from a number are facts too:** first into the brief, with
  the source; without one, as an open question, and not into the text. «Самая лёгкая» needs the weight
  of every model compared; «с запасом на одно место» does not follow from «3 места».
- **Free of a source:** what a word means and how such a thing works by definition, «пьезоподжиг даёт
  искру». It adds no number, no promise and no advice: «спички не нужны» already needs a source.

**Length:** none is set. The text ends when the jobs above are done for this category.

**Style Rules:**

* **No Fluff:** Ban phrases like "в современном мире", "у сучасному світі".
* **Evergreen:** No exact prices (at most "от 100 грн" / "від 100 грн"), no dates.
* **Formatting:** Use bold for key terms, lists for readability.

## 3. Meta

Create `{dir}/meta/{slug}_meta.json` in the shape `validate.meta` reads:

```json
{"h1": "...", "meta": {"title": "...", "description": "..."}}
```

An optional top-level `"language": "ru"` or `"uk"` names the language of the file.

* `h1`: the same as in the Markdown; an empty one is a FAIL.
* `title`: 30-60 chars including the ` | {brand}` suffix (`[project] brand` of `project.toml`;
  no brand, no suffix). Contains the main keyword. A colon is a FAIL; words such as «быстро»,
  «швидко», «качественный», «якісний», «лучшие цены», «найкращі ціни» give a WARNING.
* `description`: 100-160 chars. Contains the main keyword and the client phrases of
  `project.toml` for the language: `[meta] required_phrases` (FAIL when missing) and
  `recommended_phrases` (WARNING).
* `title` and `description` each name a confirmed difference of this category (Facts above).
  Promise prices or availability only when `brief.md` confirms them.
* A draft of `llm-keywords meta` is raw material: rewrite it by these rules.

## 4. Next step

Checks, review and hand-over: `prompts/deliver.md`.
