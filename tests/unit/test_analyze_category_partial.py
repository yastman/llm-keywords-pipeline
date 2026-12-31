"""analyze.category: the brief survives partial data and prints every keyword by group."""

import json

import pytest

from llm_keywords_pipeline.analyze import category
from llm_keywords_pipeline.core.project import load_project

SLUG = "konfety"
WORDS = {
    "ru": ["шоколадные конфеты", "конфеты с орехом", "купить конфеты"],
    "uk": ["шоколадні цукерки", "цукерки з горіхом", "купити цукерки"],
}
both_langs = pytest.mark.parametrize("lang", ["ru", "uk"])


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(category, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", None)
    return tmp_path


def write(root, lang, data, name=f"{SLUG}_clean.json", encoding="utf-8"):
    base = root / "uk" if lang == "uk" else root
    path = base / "categories" / SLUG / "data" / name
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding=encoding)


def grouped(lang):
    first, second, commercial = WORDS[lang]
    return {
        "primary": [{"keyword": first, "volume": 10}],
        "supporting": [{"keyword": second, "volume": 900}],
        "commercial": [{"keyword": commercial, "volume": 50, "use_in": "meta_only"}],
    }


def brief(capsys, lang, *args):
    category.main([SLUG, "--lang", lang, *args])
    return capsys.readouterr().out


@both_langs
@pytest.mark.parametrize("name", [f"{SLUG}_clean.json", f"{SLUG}.json"])
def test_keywords_keep_their_groups(root, capsys, lang, name):
    write(root, lang, {"keywords": grouped(lang)}, name=name)
    first, second, commercial = WORDS[lang]

    out = brief(capsys, lang)
    assert "Total Volume: 960\n" in out
    assert (
        "KEYWORDS BY GROUP:\n"
        "   primary (1):\n"
        f"      - {first} (vol: 10)\n"
        "   supporting (1):\n"
        f"      - {second} (vol: 900)\n"
        "   commercial (1):\n"
        f"      - {commercial} (vol: 50, meta only)\n"
    ) in out

    keywords = json.loads(brief(capsys, lang, "--json"))["keywords"]
    assert {g: [kw["keyword"] for kw in items] for g, items in keywords["groups"].items()} == {
        "primary": [first],
        "supporting": [second],
        "commercial": [commercial],
    }
    assert (keywords["count"], keywords["total_volume"]) == (3, 960)
    assert keywords["core_keywords"] == [first, second]
    assert keywords["commercial_keywords"] == [commercial]


@both_langs
@pytest.mark.parametrize("name", [f"{SLUG}_clean.json", f"{SLUG}.json"])
def test_flat_list_prints_every_keyword_without_a_group(root, capsys, lang, name):
    keywords = [{"keyword": f"{WORDS[lang][0]} {n}", "volume": n} for n in range(25)]
    write(root, lang, {"keywords": keywords}, name=name)

    out = brief(capsys, lang)

    assert "   no group (25):\n" in out
    for kw in keywords:
        assert f"      - {kw['keyword']} (vol: {kw['volume']})\n" in out


@both_langs
@pytest.mark.parametrize("name", [f"{SLUG}_clean.json", f"{SLUG}.json"])
@pytest.mark.parametrize("empty", [{"volume": None}, {}], ids=["null", "absent"])
def test_missing_volume_is_a_dash_and_adds_nothing(root, capsys, lang, name, empty):
    first, second, _ = WORDS[lang]
    groups = {
        "primary": [{"keyword": first, **empty}],
        "secondary": [{"keyword": second, "volume": 200}],
    }
    write(root, lang, {"keywords": groups}, name=name)

    out = brief(capsys, lang)
    assert f'Primary: "{first}" (vol: -)' in out
    assert f"      - {first} (vol: -)\n" in out
    assert "Total Volume: 200\n" in out

    keywords = json.loads(brief(capsys, lang, "--json"))["keywords"]
    assert keywords["primary"]["volume"] is None
    assert keywords["total_volume"] == 200


@both_langs
@pytest.mark.parametrize(
    ("stats", "printed"),
    [
        ({"total_volume": 960}, None),
        ({"before": 9}, None),
        ({"after": 3}, None),
        ({"before": 9, "after": 3}, "   Before: 9 → After: 3 keywords\n"),
        ({"reduction_percent": 66}, "   Reduction: 66%\n"),
        ({"clusters_count": 2}, "   Clusters: 2\n"),
    ],
)
def test_stats_print_only_what_they_hold(root, capsys, lang, stats, printed):
    write(root, lang, {"keywords": grouped(lang), "stats": stats})

    out = brief(capsys, lang)

    assert "Coverage Target:" in out
    if printed is None:
        assert "CLUSTERING STATS" not in out
    else:
        assert f"CLUSTERING STATS:\n{printed}\n" in out


@both_langs
@pytest.mark.parametrize(
    ("count", "depth", "coverage"),
    [(5, "shallow", "70%"), (15, "medium", "60%"), (16, "deep", "50%")],
)
def test_brief_gives_coverage_but_no_structure_or_length(
    root, capsys, lang, count, depth, coverage
):
    keywords = [{"keyword": f"{WORDS[lang][0]} {n}", "volume": 1} for n in range(count)]
    write(root, lang, {"keywords": {"primary": keywords}})

    out = brief(capsys, lang)
    assert out.endswith(f"CONTENT RECOMMENDATIONS:\n   Coverage Target: {coverage}\n\n")
    assert f"Semantic Depth: {depth}\n" in out

    content = json.loads(brief(capsys, lang, "--json"))["content"]
    assert set(content) == {"keyword_requirements", "quality"}
    assert set(content["keyword_requirements"]) == {"coverage_target", "density", "note"}
    assert content["keyword_requirements"]["coverage_target"] == coverage
    assert content["quality"]["water_percent"] == {"min": 40, "max": 75}

    with pytest.raises(SystemExit) as exc:
        category.main(["--list", "--lang", lang])
    assert exc.value.code == 0
    listing = capsys.readouterr().out
    header = next(line for line in listing.splitlines() if line.startswith("Slug"))
    assert header.split() == ["Slug", "Name", "Keywords", "Volume", "Depth", "Cluster"]
    assert f"{depth:<10} no\n" in listing
    assert " words" not in listing


@both_langs
def test_old_seo_titles_are_ignored(root, capsys, lang):
    write(root, lang, {"keywords": grouped(lang), "seo_titles": {"h1": WORDS[lang][0]}})

    assert "SEO TITLES" not in brief(capsys, lang)


@both_langs
@pytest.mark.parametrize("name", [f"{SLUG}_clean.json", f"{SLUG}.json"])
def test_json_with_a_bom_is_read(root, capsys, lang, name):
    write(root, lang, {"keywords": grouped(lang)}, name=name, encoding="utf-8-sig")

    assert f'Primary: "{WORDS[lang][0]}"' in brief(capsys, lang)


def test_bom_does_not_hide_the_first_csv_category(root, monkeypatch, capsys):
    csv_path = root / "structure.csv"
    csv_path.write_text(f"L3: {SLUG},,\n{WORDS['ru'][0]},,100\n", encoding="utf-8-sig")
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)

    assert f"      - {WORDS['ru'][0]} (vol: 100)\n" in brief(capsys, "ru")


@both_langs
def test_list_without_categories_fails_naming_the_folder(root, lang):
    with pytest.raises(SystemExit) as exc:
        category.main(["--list", "--lang", lang])

    assert exc.value.code == (
        f"No {lang} categories with keywords in: {category.get_categories_dir(lang)}"
    )


def test_csv_volume_with_a_space_keeps_the_keyword(root, monkeypatch, capsys):
    csv_path = root / "structure.csv"
    csv_path.write_text(
        f"L3: {SLUG},,\nконфеты,,1\u00a0900\nвафли,,—\nбез частоты,,нет\nпусто,,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)

    category.main([SLUG, "--json"])
    result = capsys.readouterr()
    keywords = json.loads(result.out)["keywords"]["all_keywords"]
    assert keywords == [
        {"keyword": "конфеты", "volume": 1900},
        {"keyword": "вафли", "volume": None},
    ]
    assert result.err == (
        f"⚠️  {csv_path}: keywords skipped, the volume is not a number: "
        "«без частоты» 'нет', «пусто» ''\n"
    )


def write_csv_and_folders(root, monkeypatch, names, folders):
    """A structure CSV of names and a _clean.json of 3 keywords in each folder."""
    csv_path = root / "structure.csv"
    csv_path.write_text("".join(f"L3: {n},,\n{n},,100\n" for n in names), encoding="utf-8")
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)
    for folder in folders:
        path = root / "categories" / folder / "data" / f"{folder}_clean.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"keywords": grouped("ru")}), encoding="utf-8")


def list_csv(root, monkeypatch, capsys, names, folders):
    write_csv_and_folders(root, monkeypatch, names, folders)
    with pytest.raises(SystemExit) as exc:
        category.main(["--list"])
    assert exc.value.code == 0
    return capsys.readouterr()


@pytest.mark.parametrize(
    ("name", "slug", "folder", "value"),
    [
        ("Очистители стёкол", "ochistiteli-styokol", "ochistiteli-stekol", "ochistiteli-stekol"),
        ("Воски", "voski", "car-wax", "<folder>"),
    ],
)
def test_list_names_the_slug_line_of_a_category_with_another_folder(
    data_root, root, monkeypatch, capsys, name, slug, folder, value
):
    names = [name, "Конфеты"]
    result = list_csv(root, monkeypatch, capsys, names, [folder, "konfety"])
    assert result.err == (
        f"⚠️  {name}: no folder {slug}. If it has another folder, "
        f'set in [slugs.ru] of project.toml: "{name}" = "{value}"\n'
        f"Folders with no category in the CSV: {folder}\n"
    )

    line = f'[slugs.ru]\n"{name}" = "{folder}"\n'
    (root / "project.toml").write_text(line, encoding="utf-8")
    load_project.cache_clear()
    result = list_csv(root, monkeypatch, capsys, names, [])
    assert result.err == ""
    assert [row.split()[0] for row in result.out.splitlines() if " 960 " in row] == [
        folder,
        "konfety",
    ]


@pytest.mark.parametrize(
    ("names", "folders"),
    [(["Конфеты", "Воски"], ["konfety"]), (["Конфеты"], ["konfety", "l2-hub"])],
    ids=["no folder yet", "folder outside the CSV"],
)
def test_list_is_silent_when_no_folder_can_be_the_category(
    data_root, root, monkeypatch, capsys, names, folders
):
    assert list_csv(root, monkeypatch, capsys, names, folders).err == ""


@pytest.mark.parametrize("args", [[], ["--json"]], ids=["plain", "json"])
def test_brief_from_the_csv_names_the_slug_line_of_its_category(
    data_root, root, monkeypatch, capsys, args
):
    names = ["Очистители стёкол", "Воски"]
    write_csv_and_folders(root, monkeypatch, names, ["ochistiteli-stekol"])

    category.main(["ochistiteli-styokol", *args])

    result = capsys.readouterr()
    assert result.err == (
        "⚠️  Очистители стёкол: no folder ochistiteli-styokol. If it has another folder, "
        'set in [slugs.ru] of project.toml: "Очистители стёкол" = "ochistiteli-stekol"\n'
        "Folders with no category in the CSV: ochistiteli-stekol\n"
    )
    if args:
        brief = json.loads(result.out)
        assert (brief["meta"]["source"], brief["keywords"]["count"]) == ("csv", 1)
    else:
        assert "CSV fallback" in result.out


@pytest.mark.parametrize(
    "folders",
    [["voski"], ["konfety", "l2-hub"]],
    ids=["no unmatched folder", "category has its folder"],
)
def test_brief_from_the_csv_is_silent_when_no_folder_can_be_its_category(
    data_root, root, monkeypatch, capsys, folders
):
    write_csv_and_folders(root, monkeypatch, ["Конфеты", "Воски"], folders)
    (root / "categories/konfety/data/konfety_clean.json").unlink(missing_ok=True)

    category.main(["konfety"])

    result = capsys.readouterr()
    assert "CSV fallback" in result.out
    assert result.err == ""


def test_list_of_a_csv_without_categories_fails_naming_the_csv(root, monkeypatch):
    csv_path = root / "structure.csv"
    csv_path.write_text("L1: Каталог,,\n", encoding="utf-8")
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)

    with pytest.raises(SystemExit) as exc:
        category.main(["--list"])

    assert exc.value.code == f"No ru categories with keywords in: {csv_path}"


def test_no_keywords_error_names_the_sources(root, capsys):
    with pytest.raises(SystemExit) as exc:
        category.main([SLUG])

    out = capsys.readouterr().out
    assert exc.value.code == 1
    assert str(root / "categories" / SLUG / "data" / f"{SLUG}_clean.json") in out
    assert "semantics_csv" in out
    assert "seo-clean" not in out


@both_langs
def test_large_raw_list_points_to_the_grouping_step(root, capsys, lang):
    keywords = [{"keyword": f"{WORDS[lang][0]} {n}", "volume": 1} for n in range(16)]
    write(root, lang, {"keywords": keywords}, name=f"{SLUG}.json")

    out = brief(capsys, lang)

    assert f"{SLUG}_clean.json (AGENTS.md, шаг 4)" in out
    assert f"clean {SLUG}" not in out


def listing(capsys, lang):
    with pytest.raises(SystemExit):
        category.main(["--list", "--lang", lang])
    return next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith(SLUG))


@pytest.fixture(params=["folders", "structure_csv"])
def list_source(request, root, monkeypatch):
    """--list goes by the category folders or, for ru, by the structure CSV when it is set."""
    if request.param == "structure_csv":
        csv_path = root / "structure.csv"
        csv_path.write_text(f"L3: {SLUG},,\n{WORDS['ru'][0]},,100\n", encoding="utf-8")
        monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)


@both_langs
@pytest.mark.parametrize("has_primary", [True, False])
def test_empty_primary_is_shown_as_not_grouped(root, list_source, capsys, lang, has_primary):
    groups = grouped(lang)
    if not has_primary:
        groups["supporting"] += groups["primary"]
        groups["primary"] = []
    write(root, lang, {"keywords": groups})

    out = brief(capsys, lang)
    result = json.loads(brief(capsys, lang, "--json"))

    assert ("Clean JSON (clustered)" in out) is has_primary
    assert ("Clean JSON (not grouped yet)" in out) is not has_primary
    assert ("(AGENTS.md, шаг 4)" in out) is not has_primary
    assert f"Need Clustering: {'No' if has_primary else 'Yes'}\n" in out
    assert result["meta"]["needs_clean"] is not has_primary
    assert result["keywords"]["need_clustering"] is not has_primary
    assert listing(capsys, lang).endswith(" no" if has_primary else " YES")


@both_langs
@pytest.mark.parametrize(
    ("name", "shown"), [("Своя назва", "Своя назва"), (SLUG, "З мапи"), ("", "З мапи")]
)
def test_category_name_is_the_name_of_the_file(root, monkeypatch, capsys, lang, name, shown):
    monkeypatch.setattr(category, "get_mappings_for_lang", lambda lang: ({}, {SLUG: "З мапи"}))
    write(root, lang, {"name": name, "keywords": grouped(lang)})

    assert f": {shown}\nSlug: {SLUG}\n" in brief(capsys, lang)
    assert json.loads(brief(capsys, lang, "--json"))["meta"]["category_name"] == shown
    assert f" {shown} " in listing(capsys, lang)


def test_list_by_the_structure_csv_takes_the_name_of_the_file(root, monkeypatch, capsys):
    csv_path = root / "structure.csv"
    csv_path.write_text(f"L3: {SLUG},,\n{WORDS['ru'][0]},,100\n", encoding="utf-8")
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)
    write(root, "ru", {"name": "Своё название", "keywords": grouped("ru")})

    assert " Своё название " in listing(capsys, "ru")


@both_langs
@pytest.mark.parametrize("name", [f"{SLUG}_clean.json", f"{SLUG}.json"])
def test_file_without_keywords_is_shown_as_not_grouped(root, list_source, capsys, lang, name):
    """sync.semantics --categories leaves such a file for a category with no CSV rows."""
    groups = {"primary": [], "secondary": [], "supporting": [], "commercial": []}
    write(root, lang, {"keywords": groups}, name=name)

    assert listing(capsys, lang).split()[2:] == ["0", "0", "empty", "YES"]

    out = brief(capsys, lang)
    result = json.loads(brief(capsys, lang, "--json"))

    assert ("Clean JSON (not grouped yet)" in out) is name.endswith("_clean.json")
    assert "   Count: 0\n" in out
    assert "Primary: not set" in out
    assert "Need Clustering: Yes\n" in out
    assert (result["keywords"]["count"], result["keywords"]["primary"]) == (0, None)
    assert result["meta"]["needs_clean"] is True


def test_legend_of_the_list_names_each_depth(root, capsys):
    write(root, "ru", {"keywords": {"primary": []}})

    with pytest.raises(SystemExit):
        category.main(["--list"])

    legend = capsys.readouterr().out.split("Semantic Depth:\n")[1].splitlines()
    assert [line.split(":")[0].strip() for line in legend] == ["empty", "shallow", "medium", "deep"]


@both_langs
def test_commercial_keywords_only_leave_the_brief_without_a_main_one(root, capsys, lang):
    phrase = WORDS[lang][2]
    write(root, lang, {"keywords": {"primary": [], "commercial": grouped(lang)["commercial"]}})

    assert listing(capsys, lang).split()[2:] == ["1", "50", "shallow", "YES"]

    out = brief(capsys, lang)
    result = json.loads(brief(capsys, lang, "--json"))

    assert "Primary: not set" in out
    assert "Core (topic): 0 " in out
    assert "Commercial: 1 " in out
    assert f"   commercial (1):\n      - {phrase} (vol: 50, meta only)\n" in out
    assert result["keywords"]["primary"] is None
    assert result["keywords"]["core_keywords"] == []
    assert result["keywords"]["commercial_keywords"] == [phrase]
    assert result["meta"]["needs_clean"] is True


def test_slug_that_the_structure_csv_lacks_is_an_error(root, monkeypatch, capsys):
    csv_path = root / "structure.csv"
    csv_path.write_text(f"L3: {SLUG},,\n{WORDS['ru'][0]},,100\n", encoding="utf-8")
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)

    with pytest.raises(SystemExit) as exc:
        category.main(["pechene"])

    assert exc.value.code == 1
    assert "No keywords found for slug: pechene" in capsys.readouterr().out


def test_list_by_the_structure_csv_shows_its_keywords_without_a_file(root, monkeypatch, capsys):
    csv_path = root / "structure.csv"
    csv_path.write_text(f"L3: {SLUG},,\n{WORDS['ru'][0]},,100\n", encoding="utf-8")
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)

    assert listing(capsys, "ru").split() == [SLUG, SLUG, "1", "100", "shallow", "no"]


@pytest.mark.parametrize("args", [[SLUG], ["--list"]], ids=["slug", "list"])
@pytest.mark.parametrize(
    ("separator", "encoding", "reason"),
    [
        (";", "utf-8", "the separator is «;»; save it as CSV with commas"),
        (",", "cp1251", "not UTF-8; save it as CSV in UTF-8"),
    ],
)
def test_unreadable_structure_csv_is_one_line(root, monkeypatch, args, separator, encoding, reason):
    csv_path = root / "structure.csv"
    text = f"L1: Каталог,,\nL3: {SLUG},1,\nконфеты,,100\n"
    csv_path.write_text(text.replace(",", separator), encoding=encoding)
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)

    with pytest.raises(SystemExit) as exc:
        category.main(args)

    assert exc.value.code == f"❌ {csv_path}: {reason}"


@pytest.mark.parametrize("args", [[SLUG], ["--list"]], ids=["slug", "list"])
@pytest.mark.parametrize(
    "text",
    [
        "L3: Конфеты, вафли;1;\nвафли;;1900\n",
        f"L3: {SLUG}\nвафли, конфеты;;1 900\n",
        f"L3: {SLUG}\nвафли;;—\n",
        f'"L3: {SLUG}, вафли";;\n',
    ],
    ids=["comma in the category", "comma in the keyword", "dash", "header only"],
)
def test_semicolon_separator_is_named_whatever_commas_the_phrases_hold(
    root, monkeypatch, capsys, args, text
):
    csv_path = root / "structure.csv"
    csv_path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)

    with pytest.raises(SystemExit) as exc:
        category.main(args)

    assert exc.value.code == f"❌ {csv_path}: the separator is «;»; save it as CSV with commas"
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "name",
    [
        "конфеты; вафли",
        "конфеты; 5 кг; вафли",
        "конфеты;",
        "конфеты;;",
        "конфеты; 1; 5 кг",
        "вафли; халва; 5; 7",
    ],
)
def test_semicolon_in_a_phrase_is_not_a_separator(root, monkeypatch, capsys, name):
    csv_path = root / "structure.csv"
    text = f"L1: {name},,\nL2: {name},,\nL3: {SLUG},1,\n{name},,100\n"
    csv_path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)

    assert f"      - {name} (vol: 100)\n" in brief(capsys, "ru")


def test_missing_structure_csv_is_named(root, monkeypatch, capsys):
    csv_path = root / "structure.csv"
    monkeypatch.setattr(category.config, "SEMANTICS_CSV", csv_path)
    write(root, "ru", {"keywords": grouped("ru")})
    line = f"⚠️  [paths] semantics_csv of project.toml: no file {csv_path}\n"

    for args, code, err in (
        (["--list"], 0, line),
        (["net"], 1, line),
        (["--list", "--lang", "uk"], 0, ""),
    ):
        if "uk" in args:
            write(root, "uk", {"keywords": grouped("uk")})
        with pytest.raises(SystemExit) as exc:
            category.main(args)
        assert (exc.value.code, capsys.readouterr().err) == (code, err)


@both_langs
@pytest.mark.parametrize("name", [f"{SLUG}_clean.json", f"{SLUG}.json"])
@pytest.mark.parametrize("args", [[SLUG], ["--list"]], ids=["slug", "list"])
def test_broken_json_is_one_line(root, lang, name, args):
    write(root, lang, ["x"], name=name)

    with pytest.raises(SystemExit) as exc:
        category.main([*args, "--lang", lang])

    path = category.get_categories_dir(lang) / SLUG / "data" / name
    assert exc.value.code == f"❌ {path}: must hold a JSON object"
