# STRUCTURE: which categories the shop needs

Step 1 of the workflow in `AGENTS.md`, once per shop, and again when a new export brings keywords
that fit no approved category. A shop whose keywords were split before this step existed needs it only
for such keywords or when the owner asks. You propose, the owner approves; only then are the keywords
split.

**Input:** `brief.md` (sections `Categories`, `Assortment`, `Bans`, `Keyword rules`) and the keyword
export of each language, a file in `sources/`.
**Output:** two kinds of files in `$LLM_KEYWORDS_PROJECT_ROOT/`:

- `structure.md`: the proposal for the owner, one for all languages;
- `structure_keywords_{lang}.csv`: the place of each keyword, one per export.

After the owner's answer also the section `Categories` of `brief.md`.
**Done when:** the row counts match (section 3), the owner has answered on each row of the proposal,
and `brief.md` holds the approved list.

## 1. What may be missing

| Missing | Do |
| --- | --- |
| Volumes, all or some | Write `no data`, never an estimate; a sum adds only the known volumes. Decide by meaning and assortment, and say so in the reason |
| Assortment or product counts | Ask the owner for a price list or a list of goods. Until then write `no data` in Products and propose no `create`: that category waits under `Questions` of `structure.md` |
| Categories on the site | Normal for a new shop: propose the whole tree from the assortment and the export |
| Export of one language | Build the tree from the export of the other: both languages share it |
| Any export | Ask the owner for one. If there is none, propose by the assortment alone, with the category name as the main keyword and `no data` as the sum; write no CSV. The split of keywords waits for an export |

## 2. Rules

1. **One category = one buyer intent.** Keywords with one meaning go to one page, not to several
   similar ones: Google counts substantially similar pages that are closer to search results than to
   a clear, browseable hierarchy as
   [doorway abuse](https://developers.google.com/search/docs/essentials/spam-policies).
   - A disputed pair: compare the top 10 of both queries by hand, with no paid API. Many shared URLs
     hint at one page. It is no fixed number: one source takes
     [3](https://openserp.dev/blog/keyword-clustering-serp-overlap), another
     [7](https://kaiku.ca/en/documentation/serp-clusters). Cannot compare: name the pair under
     `Questions`.
2. **Only what the shop sells.** Demand without goods goes to the list `Assortment ideas`, not into
   a category. Google asks for `noindex` on
   [a category with no items](https://developers.google.com/search/docs/specialty/ecommerce/designing-a-url-structure-for-ecommerce-sites).
3. **Few goods or little demand: no subcategory by default**, the keywords go to the parent. A guide,
   not a limit: in a [study of 100 shops](https://searchengineland.com/how-many-products-ecommerce-category-page-needs-502741)
   visibility grew up to 9-16 products, then slowly, and that is a correlation. Give the numbers, the
   owner decides.
4. **An informational query** («как выбрать», «як зберігати») never becomes a category.
5. **Colour, size, weight and the like stay a filter**, their keywords go to the category they
   filter, unless the value has its own demand and its own assortment. Google sees
   [often no good reason](https://developers.google.com/crawling/docs/faceted-navigation) to let
   filtered lists be crawled.
6. **An existing category is renamed, merged or removed only with the mark** `URL changes, redirect
   needed: {old URL} → {new URL}` in the reason. A new name at the old address: write `URL stays`.

Parent: the shop is a tree that a buyer walks
[by links](https://developers.google.com/search/docs/specialty/ecommerce/help-google-understand-your-ecommerce-site-structure),
menu → category → subcategory → product. A top category has the parent `-`.

## 3. Give each keyword one place

Copy every row of the export, in its order, into `structure_keywords_{lang}.csv` with the columns
`keyword,volume,place,category,reason`:

| `place` | When | `category` | `reason` |
| --- | --- | --- | --- |
| `category` | It fits a category of the proposal | its slug | empty |
| `none` | No category for it: demand without goods, an informational query | empty | which of them |
| `excluded` | A rule of `brief.md` drops it, or it repeats an earlier row | slug, if one fits | the rule, or `repeat` |

The slug: `AGENTS.md`, Workflow, step 2. A keyword of a merged or not created category carries the
slug of the page that takes it.

Reconcile: the rows of the export = `category` + `none` + `excluded`. Count them with a command, not
by eye, and write the four numbers into `structure.md`. They differ: find the lost or doubled row
before you go on.

## 4. Write the proposal

`structure.md`, with every existing category, every new one and every candidate you turned down:

```markdown
# Structure: SweetBox
Proposed: 2026-11-18. Status: waits for the owner.

| Category | Parent | Action | Main keyword | Sum of volumes | Products | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| Шоколадні цукерки | - | keep | шоколадні цукерки | 5400 | 42 | Own intent |
| Подарункові набори | - | create | подарункові набори цукерок | 1900 | 18 | Own demand, goods in the price list |
| Цукерки в коробках | Шоколадні цукерки | merge | цукерки в коробках | 320 | 6 | Same intent as the parent. URL changes, redirect needed: /tsukerky-v-korobkakh → /shokoladni-tsukerky |
| Льодяники | - | rename | льодяники на паличці | 880 | 12 | Now «Карамель на паличці», buyers search «льодяники». URL stays |
| Червоні льодяники | Льодяники | do not create | червоні льодяники | 40 | 2 | Colour: a filter, keywords go to the parent |

## Assortment ideas
- «зефір»: 3 keywords, sum 700, no goods.

## Keywords without a category
- Informational: 14 keywords.

## Row count
- uk: export 214 = category 183 + none 17 + excluded 14.

## Questions
- none
```

- Actions: `keep`, `create`, `merge`, `rename`, `do not create`. To remove a category is `merge` into
  the page that takes its address.
- `merge`: the row is the page that goes, the reason names the page that takes it.
- Two exports: main keyword and sum for each, as `uk: ... / ru: ...`; never add the languages up.
- A keyword counts in one row only: the sum of a page that goes or is not created is not repeated in
  the row that takes it.

Then **stop**: show the owner the table, the lists and the questions, and wait. Before the answer
`brief.md`, `project.toml`, the master CSV and `categories/` stay as they are.

## 5. After the owner's answer

1. Bring `structure.md` and the CSV in line with the answer: a row the owner turned down gives its
   keywords to the parent or to `none`. Count again. Status: `approved`, with the owner's words and
   the date.
2. Write the approved list into `brief.md`, section `Categories`, in the form of
   `prompts/intake.md`, section Output, with the owner as the source.
   - Not yet on the site: URL `-`, status `not on the site yet, slug {slug}`. When the owner has
     created it, put in its URL; the slug then follows the URL.
   - Merged or renamed with a new address: the old URL stays until the owner confirms the new one and
     the redirect, status `waits for the redirect to {new URL}`.
3. Copy the reasons of `none` and `excluded` by `prompts/intake.md`, section Excluding keywords;
   a `repeat` needs no record.
4. Go on with `AGENTS.md`, Workflow, step 2: the rows with the place `category` go into the master
   CSV. One that exists already is edited, not replaced: its `type` and `use_in` stay.
5. A slug changes only together with the address: in the master CSV, in the names of the folder and
   its files for each language, and in `id` of `_clean.json`.

You do not create categories or redirects on the site: name them to the owner as their part.
A text for a category with no URL may be written, but no page links to it: `prompts/produce.md`,
section Text.
