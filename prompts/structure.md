# STRUCTURE: which categories the shop needs

Step 2 of the workflow in `AGENTS.md`. You propose, the owner approves; only then are keywords split.

- The proposal: once per shop, again when a new export calls for a category the approved list lacks
  or the owner asks. Keywords already split: the categories in `brief.md` count as approved.
- Each export: section 3, then section 5 from item 3, also when it needs no proposal. Then no
  owner approves its `none` rows: goods or a service that `brief.md` does not settle are `pending`,
  ask by `prompts/clean.md`, section 3.

**Input:** `brief.md` (sections `Categories`, `Assortment`, `Bans`, `Keyword rules`, `Open questions`)
and for each export the two files of `prompts/clean.md`: `clean_keywords_{lang}.csv` with all its rows,
`structure_keywords_{lang}.csv` with the `excluded` ones.
**Output:** two kinds of files in `$LLM_KEYWORDS_PROJECT_ROOT/`:

- `structure.md`: the proposal for the owner, one for all languages;
- `structure_keywords_{lang}.csv`: the place of each keyword of the export.

After the owner's answer also the section `Categories` of `brief.md`. Write reasons and questions in
the owner's language; headings, actions, statuses and words in `backticks` stay as they stand here.
**Done when:** the row counts match (section 3), and after a proposal the owner has answered on each
row and `brief.md` holds the approved list.

## 1. What may be missing

| Missing | Do |
| --- | --- |
| Volumes, all or some | `no data` in `structure.md`, an empty cell in the CSV, never an estimate; a sum adds only the known volumes. Decide by meaning and assortment, and say so in the reason |
| Assortment or product counts | Ask the owner for a price list or a list of goods. Until then write `no data` in Products and propose no `create`: that category waits under `Questions` |
| Categories on the site | Normal for a new shop: propose the whole tree from the assortment and the export |
| Export of one language | Build the tree from the export of the other: both languages share it |
| Any export | Ask the owner for one. If there is none, propose by the assortment alone, with the category name as the main keyword and `no data` as the sum. Section 3 and the split wait for an export |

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
6. **An existing category is renamed, merged or removed only with a redirect** `{old URL} → {new URL}`
   in the reason, which says that the URL changes. A new label alone is `keep`, the label in the reason.

Parent: the shop is a tree that a buyer walks
[by links](https://developers.google.com/search/docs/specialty/ecommerce/help-google-understand-your-ecommerce-site-structure),
menu → category → subcategory → product. A top category has the parent `-`.

## 3. Give each keyword one place

Bring every row of `clean_keywords_{lang}.csv`, in its order, into `structure_keywords_{lang}.csv` with
the columns `keyword,volume,place,category,counted_in,reason`. A row with the status `excluded` is
there already: keep its place and reason, add the `category` its line of the table asks for. For any
other row the first line that applies is its place:

| `place` | When | `category` | `counted_in` | `reason` |
| --- | --- | --- | --- | --- |
| `excluded` | The status `merged` | empty | empty | `repeat` |
| `excluded` | Moved to the list of `{other}`, the other language, by `prompts/clean.md` | empty | empty | `moved to {other}` |
| `pending` | The answer to a question in `Open questions` decides whether it stays. Whether a part of other goods is also sold on its own is no such question, see below | empty | empty | the question |
| `none` | No goods for it («зефір»), a service or used goods `brief.md` does not offer, irrelevant («робота кур'єром»), informational, or declined by the owner and no page takes it; also when `brief.md` already says so | empty | empty | the actual one |
| `excluded` | Another rule of `brief.md` drops it, or it names another brand | slug of the page it fits | empty | the rule |
| `category` | A page takes it | slug of that page | slug of its own row in the table of section 4; with a new proposal, draft that table first | empty |

- A page is a category, proposed or approved, or the home page, slug `home`. Home takes the queries
  about the shop or its goods as a whole that name no category: «магазин солодощів», «солодощі оптом».
- There are goods for it, so it is not `none`, when the shop sells:
  - the same goods without its attribute (weight, size, for whom): «цукерки 5 кг», «жіночі цукерки».
    The page of those goods takes it;
  - the thing only as a part of other goods, «ніж складний» with a knife only in a set of dishes:
    their page takes it, until the owner says that it is not sold on its own, then `none`;
  - goods with zero stock in the price list: they count as sold, no question. Name them in the reason
    of their category.
- A keyword that names two categories or a set of two goods, «цукерки та печиво оптом», goes to one
  page: the common parent of both, else the category it names first.
- A keyword of a merged, declined or not created category goes to the page that takes it, `counted_in`
  keeps the slug of its own row. Everywhere else the two slugs are the same.
- A `pending` row goes neither into the master CSV nor into a list of dropped keywords. Once the owner
  answers, give it its place by this table, then section 5 from item 3.

Reconcile: the rows of `clean_keywords_{lang}.csv` = `category` + `none` + `excluded` + `pending`.
Count them with a command and write the five numbers into `structure.md`. They differ: find the row first.

## 4. Write the proposal

`structure.md`, with the home page, each existing or new category and each candidate you turned down:

```markdown
# Structure: SweetBox
Proposed: 2026-11-18. Status: waits for the owner.

| Category | Slug | Parent | Action | Main keyword | Sum of volumes | Products | Reason |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Головна | home | - | keep | магазин солодощів | 900 | 72 | Запити про магазин загалом |
| Шоколадні цукерки | shokoladni-tsukerky | - | keep | шоколадні цукерки | 5400 | 42 | Окремий намір покупця |
| Подарункові набори | podarunkovi-nabory | - | create | подарункові набори цукерок | 1900 | 18 | Є попит, товари є в прайсі |
| Цукерки в коробках | tsukerky-v-korobkakh | Шоколадні цукерки | merge | цукерки в коробках | 320 | 6 | Той самий намір, ключі бере «Шоколадні цукерки». URL зміниться, потрібен редирект: /tsukerky-v-korobkakh → /shokoladni-tsukerky |
| Льодяники | karamel-na-palychtsi | - | rename | льодяники на паличці | 880 | 12 | Зараз «Карамель на паличці», шукають «льодяники». URL зміниться, потрібен редирект: /karamel-na-palychtsi → /lodianyky |
| Червоні льодяники | chervoni-lodianyky | Льодяники | do not create | червоні льодяники | 40 | 2 | Колір: це фільтр, ключі бере «Льодяники» |

## Assortment ideas
- «зефір»: 3 keywords, sum 700.

## Keywords without a category
- Інформаційні, 2: «цукерки рецепт», «цукерки картинки».
- Сторонні, 1: «робота кур'єром».
- Немає товару, 3: «зефір», «зефір оптом», «купити зефір».

## Row count
- uk: rows 203 = category 180 + none 6 + excluded 14 + pending 3.

## Questions
- Чи є роздріб? Чекають 3: «цукерки роздріб», «шоколад роздріб», «льодяники поштучно».
```

- Actions: `keep`, `create`, `merge`, `rename`, `do not create`. To remove a category is `merge`.
- `merge`: the row is the page that goes, the reason names the page that takes its address.
- Slug, by `AGENTS.md`, Workflow, step 3: a new category gets it here, a renamed one keeps its own.
- Main keyword: the most frequent of the row's keywords that a seller would write as the heading of
  this page: «шоколадні цукерки», not «цукерки шоколад», even if the second has more volume. None
  such: the category name; once approved, it goes into the master CSV with an empty volume.
- Sum of volumes: the CSV rows with this slug in `counted_in`, so a keyword counts in one row only.
- Products of a parent include those of its subcategories.
- Two exports: main keyword and sum for each, as `uk: ... / ru: ...`; never add the languages up.

Then **stop**: show the owner the table, the questions and the lists, with every `none` keyword by name,
and wait. Before the answer `brief.md`, `project.toml`, the master CSV and `categories/` stay as they are.

## 5. After the owner's answer

1. Bring `structure.md` and the CSV in line with the answer by section 3; a page that stays keeps its
   own keywords. Count again. Status: `approved`, with the owner's words and the date.
2. Write the approved list into `brief.md`, section `Categories`, in the form of
   `prompts/intake.md`, section Output, with the owner as the source.
   - Not yet on the site: URL `-`, status `not on the site yet`. Once created, put in its URL.
   - Merged or renamed: the old URL stays until the owner confirms the new one and the redirect, status
     `waits for the redirect to {new URL}`.
   - A new label: `Category` holds it at once; with the same URL the status is
     `on the site as «{old label}»` until the site shows the new one.
3. Copy the reasons of `none` and `excluded` by `prompts/intake.md`, section Excluding keywords;
   a `repeat` or `moved to {other}` needs no record, a `none` reason that `Keyword rules` already
   states no second line.
4. Go on with `AGENTS.md`, Workflow, step 3. A master CSV that exists already is edited, not
   replaced: the `type` and `use_in` of its rows stay.

You do not create categories or redirects on the site: name them to the owner as their part.
A text for a category with no URL may be written, but no page links to it: `prompts/produce.md`,
section Text.
