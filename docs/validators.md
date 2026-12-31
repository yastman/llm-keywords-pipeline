# Validators

What each separate command checks, its language and exit codes. One command runs every check of a
page: `prompts/deliver.md`.

`LLM_KEYWORDS_PROJECT_ROOT` points at the shop folder: `AGENTS.md`, section Shops.

| Command | Checks | Language |
| --- | --- | --- |
| `uv run llm-keywords-check-seo <file.md> "<main_keyword>"` | Main keyword in intro, upper limits of its frequency; H2 with it as information | from the path, counted from the shop folder: `uk/` in it → uk, else ru |
| `uv run llm-keywords-density <file.md> --slug <slug> --with-keywords <slug>` | Density of each category keyword except `commercial`, of words, stem groups and category substrings; spam | `--lang ru\|uk`, default below |
| `uv run llm-keywords-audit-brands <file.md>` | Brands, only the listed form; cities and strict phrases, including recognized inflections; AI fluff | from the path |
| `uv run llm-keywords-audit-water <file.md>` | Water, classic and academic nausea | `--lang ru\|uk`, default below |
| `uv run python -m llm_keywords_pipeline.validate.content <file.md> "<main_keyword>" --with-analysis <slug>` | H1/H2 structure, keyword in H1 and intro, core coverage, water, classic and academic nausea, blacklist, markdown lint, what `[content_standards]` of `project.toml` switches on; as information: `commercial` phrases found in the text, word count, FAQ | `--lang ru\|uk`, default below |
| `uv run python -m llm_keywords_pipeline.validate.meta <meta.json> --keywords <_clean.json>` | H1 not empty and with the main keyword; title and description: length, main keyword, marketing words; colon in the title; client phrases in the description; brands, cities, strict phrases and AI fluff in all three, as in the text. Verdicts and the rules it does not check: `prompts/produce.md`, section Meta | `--lang ru\|uk`, else the meta's `"language"`, else the path, else ru |
| `uv run python -m llm_keywords_pipeline.validate.uniqueness` | All categories of the data root against each other: same main keyword, H1, title or description (FAIL), same other keyword, main keywords that differ only in «для», «под», «під» or «від», or similar text (WARNING) | RU and UK, each apart; `--lang ru\|uk` for one |
| `uv run python -m llm_keywords_pipeline.validate.sources <file.md> --meta <meta.json>` | Text and meta against `brief.md`: leftover `[ПІДТВЕРДИТИ…]`, `[ПОДТВЕРДИТЬ…]` or placeholder such as `{main_keyword}` (FAIL); number, Latin word or internal link with no source, link with no address (WARNING). Latin words may also come from `[project] brand`, links from the category folders of the language | from the path |
| `uv run llm-keywords links` | All texts of one language, by the table `Categories` of `brief.md`: category no other text links to, link to a category outside the list, link with no address, generic link text such as «тут» (all WARNING). Not a part of the one command for a page | `--lang ru\|uk`, default below |

- `--lang` also picks the RU or UK `_clean.json`.
- Default of `--lang` in density, audit-water, `validate.content` and `links`: the language of
  `[project] languages` when it lists exactly one, else ru.
- Always pass the keyword source (`--with-keywords`, `--with-analysis`, `--keywords`): without
  it coverage and the meta keyword check pass on zero keywords, and density counts no phrase.
- Exit codes of the separate commands: 0 PASS, 1 WARNING, 2 FAIL. Exceptions:
  audit-brands exits 1 for any hit, and audit-water exits 0 on a WARNING, 1 on a BLOCKER.
- A missing argument, an empty slug in `--with-keywords` or `--with-analysis`, a shop folder with no
  categories or the absence of a file the check needs is exit 2. Such a file is one named in the
  arguments, the `_clean.json` of the slug in `--with-keywords`, and `brief.md` for
  `validate.sources` and `links`.
- Only audit-water exits 1 without its file, as on a BLOCKER.
- Over a whole shop a category with no `_clean.json` is no error for `validate.structural`, which
  prints `MISSING_JSON` and may exit 0, nor for `validate.uniqueness`, which compares what exists:
  their PASS does not say that every category has its keywords.
- `validate.meta --all` is a FAIL for a meta with no `_clean.json` for the same category.
- One- and two-letter prepositions («в», «на», «от») do not tell two main keywords apart:
  «конфеты в коробке» and «конфеты коробка» are the same one, a FAIL of `validate.uniqueness`.
- A file a check cannot use is exit 2 with one line naming it: not UTF-8, a folder in its place,
  broken JSON, or a `_clean.json` with no keywords or with an entry that has no phrase.
- A category cleared by `prompts/prepare.md` does not hold the other pages: their `check` names its
  `_clean.json`, on PASS too, and compares the rest.
- An empty text is never a PASS: audit-water exits 1 on it, the other checks of the
  table 2, `validate.uniqueness` and `links` also when only one of their texts is empty.
- So an empty text of another category fails the `check` of a page, under `validate.uniqueness`:
  write that text or delete its file.
- The 3% limit of `density` holds for each phrase, word, stem group and `primary` substring of
  `[density.category_substrings]` used more than 7 times; an `anti` substring is only shown.
- Function words and words of one or two characters («для», «шт») have no limit of their own, but they
  are a part of the total that the percent is taken of.
- `density` and `audit-water` do not count table cells: a table repeats a unit or a type name in
  each row for the reader, and with the cells a good comparison table would be spam.
- So no limit holds for a word of a table, except the main keyword: check-seo counts it there too.
- A slug with no category folder, in `--slug` or `[density.category_substrings]`, is a WARNING of
  `density`: with a typo in the slug the rule checks nothing.
- A broken `project.toml` is exit 2 in every command, with one line naming the file and the key
  or the parse error.
- `LLM_KEYWORDS_PROJECT_ROOT` with no folder at its path is exit 2 in every command, with one line
  naming the path.
- Only `llm-keywords check`, not a separate command, warns that the H1 of the meta differs from the
  H1 of the text; the warning stands under `validate.meta`.
- Only `llm-keywords check` warns that the text or the meta is in the other language; the warning
  stands under `validate.content` or `validate.meta`.
- In the meta a strict phrase is a FAIL; a brand, a city or AI fluff is a WARNING.
- `validate.meta --all` checks every meta of the shop folder, RU and UK, and prints paths relative
  to it.
- With `[structure.l2_forbidden]` set a page has a ninth check,
  `uv run python -m llm_keywords_pipeline.validate.structural`. On its own it takes no arguments and
  reads all categories, RU and UK.
- `validate.structural` exits 1 when `[structure.l2_forbidden]` names a slug with no category
  folder; `check` does not report it.
- `links` tells a category by the last part of its URL, so `/ua/{slug}` and `/{slug}/` are one page.
- For the same reason `links` accepts a relative address such as `({slug})`, though on the site it
  may lead elsewhere: write addresses from `/`.
- `links` counts as outside the list a category with URL `-` or with a redirect waiting, and any
  other internal address except the home page, a product page included.
- In the home text `links` also accepts the addresses of the section `Facts` of `brief.md`: the
  information pages.
- `validate.sources` wants the word after a number in `brief.md` too: «500 г» has no source in
  «500 шт».
- `validate.sources` skips the sections `Bans` and `Open questions` (names in RU and UK:
  `prompts/intake.md`, section Output).
- `validate.sources` accepts any mention in the other sections of `brief.md`, a date or a file
  name included: no finding is not proof of a fact.
- A banned name that also stands in another section, such as `Keyword rules`, still has a source, so
  the review compares the page with the bans (`prompts/deliver.md`, section Review).
- `validate.sources` does not check the meaning of a phrase, brands in Cyrillic or converted units
  (0,5 кг for 500 г).

## The page on the site

`uv run llm-keywords published {slug} [--lang ru|uk] [--url URL]` compares one published page with
the files of the shop. When to run it: `prompts/deliver.md`, section Report.

- `--lang` is required unless `[project] languages` lists exactly one language.
- It checks the title, the description, the H1, each heading, paragraph, list item and table cell of
  the text, and what closes the page from indexing.
- Exit codes: 0 the same, 1 a difference, a ban on indexing or a response other than 200, 2 not
  checked.
- Not checked as a page behind a password: response 401, or a password field after the last H1 or
  with no H1, when no text block of three or more words matched.
- The password field rule cannot tell a page behind a password from a category with a login pop-up
  whose text is cut or absent: open the page to see which it is.
- `where` in the output is the place in the file of the shop, not on the page.
- `link in the file` lists the links of a block that differs, so that they are not lost when it is
  put back.
- The command compares neither the addresses of links nor the products: a wrong address under the right
  words is a PASS.
- Neighbouring rows of a table with the same cell: the output may name both when one differs, so
  compare both.
- `next to the text` in the output names nearby lines, not a sure replacement: at the start and the
  end of the text the command cannot tell a rewritten block from lines of the site.
- The table Categories of `brief.md` has one URL column and no language: check the page of the
  second language, and a site on a temporary address, with `--url`.
- Quotes, apostrophes, dashes, spaces and HTML wrappers are no difference; letter case is.
- Text the site adds between the blocks is not reported.
- Text that JavaScript puts on the page counts as missing: the command reads the HTML of one GET.
- Lines inside `<nav>` and lines above the H1 of the file are not text of the page.
- A line of a menu outside `<nav>` can pass for a missing heading when the menu is below the H1 or
  the page lacks the H1 of the file; the output may then name the paragraph above that heading as
  missing instead.
- A short heading of a cut text passes as found when the footer has the same line, and the lines
  there are printed as the page value.
