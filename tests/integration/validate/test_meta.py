"""Integration tests for llm_keywords_pipeline.validate.meta module."""

import json
import re
from pathlib import Path

import pytest

from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.project import load_project


class TestValidateMetaFile:
    """Tests for validate_meta_file function."""

    def test_valid_meta_passes(self, tmp_path: Path):
        """Valid meta file with all required fields should pass validation."""
        meta_file = tmp_path / "test_meta.json"
        meta_data = {
            "slug": "test",
            "language": "ru",
            "meta": {
                "title": "Тестовый товар — купить, цены | Ultimate",
                "description": (
                    "Тестовый товар от производителя Ultimate. Опт и розница. Доставка по Украине. "
                    "Подбор по размеру и цвету."
                ),
            },
            "h1": "Тестовый товар",
        }
        meta_file.write_text(json.dumps(meta_data, ensure_ascii=False))

        from llm_keywords_pipeline.validate.meta import validate_meta_file

        result = validate_meta_file(str(meta_file))

        assert (result["overall"], result["errors"]) == ("PASS", [])

    def test_missing_h1_fails(self, tmp_path: Path):
        """Meta file without H1 should fail validation."""
        meta_file = tmp_path / "test_meta.json"
        meta_data = {
            "slug": "test",
            "language": "ru",
            "meta": {
                "title": "Test Title",
                "description": "Test description",
            },
        }
        meta_file.write_text(json.dumps(meta_data, ensure_ascii=False))

        from llm_keywords_pipeline.validate.meta import validate_meta_file

        result = validate_meta_file(str(meta_file))

        assert result["h1"]["value"] == ""
        assert result["overall"] == "FAIL"

    def test_invalid_json_returns_errors(self, tmp_path: Path):
        """Invalid JSON file should return errors."""
        meta_file = tmp_path / "test_meta.json"
        meta_file.write_text("{ invalid json }")

        from llm_keywords_pipeline.validate.meta import validate_meta_file

        result = validate_meta_file(str(meta_file))

        assert result["overall"] == "FAIL"
        assert len(result["errors"]) > 0

    def test_uk_language_validation(self, tmp_path: Path):
        """Ukrainian meta should use UK-specific validation patterns."""
        meta_file = tmp_path / "test_meta.json"
        meta_data = {
            "slug": "test",
            "language": "uk",
            "meta": {
                "title": "Тестовий товар — купити, ціни | Ultimate",
                "description": "Тестовий товар від виробника Ultimate. Опт і роздріб. Доставка по Україні.",
            },
            "h1": "Тестовий товар",
        }
        meta_file.write_text(json.dumps(meta_data, ensure_ascii=False))

        from llm_keywords_pipeline.validate.meta import validate_meta_file

        result = validate_meta_file(str(meta_file), lang="uk")

        assert result["lang"] == "uk"
        assert result["description"]["checks"]["required_phrases"]["passed"]


class TestValidateTitle:
    """Tests for validate_title function."""

    def test_title_length_ok(self):
        """Title within length limits should pass."""
        from llm_keywords_pipeline.validate.meta import validate_title

        title = "Активная пена для авто — купить, цены в Украине | Ultimate"
        result = validate_title(title)

        assert result["checks"]["length"]["passed"]

    def test_title_too_short(self):
        """Title below min length should fail length check."""
        from llm_keywords_pipeline.validate.meta import validate_title

        title = "Пена | Ultimate"
        result = validate_title(title)

        assert not result["checks"]["length"]["passed"]
        assert "short" in result["checks"]["length"]["message"].lower()

    def test_title_with_colon_fails(self):
        """Title with colon should fail no_colon check."""
        from llm_keywords_pipeline.validate.meta import validate_title

        title = "Товар: купить онлайн | Ultimate"
        result = validate_title(title)

        assert not result["checks"]["no_colon"]["passed"]

    def test_title_primary_keyword_found(self):
        """Title containing primary keyword should pass."""
        from llm_keywords_pipeline.validate.meta import validate_title

        title = "Активная пена — купить, цены | Ultimate"
        result = validate_title(title, primary_keywords=["активная пена"])

        assert result["checks"]["primary_keyword"]["passed"]


class TestValidateDescription:
    """Tests for validate_description function."""

    def test_description_length_ok(self):
        """Description within length limits should pass."""
        from llm_keywords_pipeline.validate.meta import validate_description

        desc = "Активная пена от производителя Ultimate. Опт и розница. Доставка по Украине. Качественная автохимия."
        result = validate_description(desc)

        assert result["checks"]["length"]["passed"]

    def test_description_no_required_phrase_by_default_ru(self):
        """No project.toml [meta]: no RU client phrase is required."""
        from llm_keywords_pipeline.validate.meta import validate_description

        desc = "Товар от производителя Ultimate. Опт и розница. Доставка."
        result = validate_description(desc, lang="ru")

        assert result["checks"]["required_phrases"]["passed"]

    def test_description_no_required_phrase_by_default_uk(self):
        """No project.toml [meta]: no UK client phrase is required."""
        from llm_keywords_pipeline.validate.meta import validate_description

        desc = "Товар від виробника Ultimate. Опт і роздріб. Доставка."
        result = validate_description(desc, lang="uk")

        assert result["checks"]["required_phrases"]["passed"]


class TestValidateH1:
    """Tests for validate_h1 function."""

    def test_h1_exact_match(self):
        """H1 with exact keyword match should pass."""
        from llm_keywords_pipeline.validate.meta import validate_h1

        result = validate_h1("Активная пена", "активная пена")

        assert result["passed"]
        assert result["form"] == "exact"

    def test_h1_plural_match(self):
        """H1 with plural form should pass."""
        from llm_keywords_pipeline.validate.meta import validate_h1

        result = validate_h1("Активные пены", "активная пена")

        assert result["passed"]
        assert result["form"] == "plural"

    def test_h1_no_match(self):
        """H1 without keyword should fail."""
        from llm_keywords_pipeline.validate.meta import validate_h1

        result = validate_h1("Моющие средства", "активная пена")

        assert not result["passed"]


class TestGetPrimaryKeywords:
    """Tests for get_primary_keywords function."""

    def test_flat_list(self):
        """A flat list has no groups: the highest volume is the main keyword."""
        from llm_keywords_pipeline.validate.meta import get_primary_keywords

        data = {
            "keywords": [
                {"keyword": "пена", "volume": 100},
                {"keyword": "активная пена", "volume": 500},
                {"keyword": "автопена", "volume": 200},
            ]
        }

        result = get_primary_keywords(data)

        assert result == ["активная пена"]

    def test_dict_of_groups(self):
        """A dict of groups gives the first primary entry."""
        from llm_keywords_pipeline.validate.meta import get_primary_keywords

        data = {"keywords": {"primary": [{"keyword": "активная пена"}]}}

        result = get_primary_keywords(data)

        assert result == ["активная пена"]


class TestMainLanguageFromPath:
    """main() takes the language from the path, relative or absolute (as check-seo)."""

    @staticmethod
    def _write_meta(root: Path, rel_dir: str) -> str:
        meta_dir = root / rel_dir / "x" / "meta"
        meta_dir.mkdir(parents=True)
        meta_file = meta_dir / "x_meta.json"
        meta_file.write_text(
            json.dumps({"h1": "x", "meta": {"title": "x", "description": "x"}}),
            encoding="utf-8",
        )
        return str(meta_file.relative_to(root))

    @staticmethod
    def _run_main(monkeypatch, capsys, argv: list[str]) -> list[dict]:
        from llm_keywords_pipeline.validate import meta

        monkeypatch.setattr("sys.argv", ["meta", *argv, "--json"])
        with pytest.raises(SystemExit) as exc:
            meta.main()
        # A one-letter title and description warn; --all also needs the absent _clean.json
        assert exc.value.code == (2 if "--all" in argv else 1)
        out = json.loads(capsys.readouterr().out)
        return out if isinstance(out, list) else [out]

    def test_all_from_data_root_checks_uk_as_uk(self, tmp_path, monkeypatch, capsys):
        """From another directory; a uk/ above the shop folder does not make its RU files UK."""
        root = tmp_path / "uk" / "shop"
        self._write_meta(root, "uk/categories")
        self._write_meta(root, "categories")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(config, "PROJECT_ROOT", root)

        results = self._run_main(monkeypatch, capsys, ["--all"])

        langs = {r["file"]: r["lang"] for r in results}
        assert langs == {
            "categories/x/meta/x_meta.json": "ru",
            "uk/categories/x/meta/x_meta.json": "uk",
        }

    def test_single_relative_uk_path_is_uk(self, tmp_path, monkeypatch, capsys):
        rel = self._write_meta(tmp_path, "uk/categories")
        monkeypatch.chdir(tmp_path)

        [result] = self._run_main(monkeypatch, capsys, [rel])

        assert result["lang"] == "uk"

    def test_single_relative_ru_path_is_ru(self, tmp_path, monkeypatch, capsys):
        rel = self._write_meta(tmp_path, "categories")
        monkeypatch.chdir(tmp_path)

        [result] = self._run_main(monkeypatch, capsys, [rel])

        assert result["lang"] == "ru"

    def test_explicit_lang_wins_over_uk_path(self, tmp_path, monkeypatch, capsys):
        rel = self._write_meta(tmp_path, "uk/categories")
        monkeypatch.chdir(tmp_path)

        [result] = self._run_main(monkeypatch, capsys, [rel, "--lang", "ru"])

        assert result["lang"] == "ru"

    def test_explicit_lang_wins_over_uk_path_with_all(self, tmp_path, monkeypatch, capsys):
        self._write_meta(tmp_path, "uk/categories")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)

        results = self._run_main(monkeypatch, capsys, ["--all", "--lang", "ru"])

        assert {r["file"]: r["lang"] for r in results} == {"uk/categories/x/meta/x_meta.json": "ru"}


class TestMainLanguagePrecedence:
    """Language precedence: --lang > meta JSON "language" > path > ru."""

    @staticmethod
    def _write_meta(root: Path, rel_dir: str, language: str) -> str:
        meta_dir = root / rel_dir / "x" / "meta"
        meta_dir.mkdir(parents=True)
        meta_file = meta_dir / "x_meta.json"
        meta_file.write_text(
            json.dumps(
                {"language": language, "h1": "x", "meta": {"title": "x", "description": "x"}}
            ),
            encoding="utf-8",
        )
        return str(meta_file.relative_to(root))

    @staticmethod
    def _run_main(monkeypatch, capsys, argv: list[str]) -> list[dict]:
        from llm_keywords_pipeline.validate import meta

        monkeypatch.setattr("sys.argv", ["meta", *argv, "--json"])
        with pytest.raises(SystemExit) as exc:
            meta.main()
        # A one-letter title and description warn; --all also needs the absent _clean.json
        assert exc.value.code == (2 if "--all" in argv else 1)
        out = json.loads(capsys.readouterr().out)
        return out if isinstance(out, list) else [out]

    def test_explicit_lang_wins_over_json_language_single(self, tmp_path, monkeypatch, capsys):
        rel = self._write_meta(tmp_path, "categories", "uk")
        monkeypatch.chdir(tmp_path)

        [result] = self._run_main(monkeypatch, capsys, [rel, "--lang", "ru"])

        assert result["lang"] == "ru"

    def test_explicit_lang_wins_over_json_language_all(self, tmp_path, monkeypatch, capsys):
        self._write_meta(tmp_path, "categories", "uk")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)

        [result] = self._run_main(monkeypatch, capsys, ["--all", "--lang", "ru"])

        assert result["lang"] == "ru"

    def test_json_language_wins_over_ru_path(self, tmp_path, monkeypatch, capsys):
        rel = self._write_meta(tmp_path, "categories", "uk")
        monkeypatch.chdir(tmp_path)

        [result] = self._run_main(monkeypatch, capsys, [rel])

        assert result["lang"] == "uk"

    def test_json_language_wins_over_uk_path(self, tmp_path, monkeypatch, capsys):
        rel = self._write_meta(tmp_path, "uk/categories", "ru")
        monkeypatch.chdir(tmp_path)

        [result] = self._run_main(monkeypatch, capsys, [rel])

        assert result["lang"] == "ru"

    def test_json_language_wins_over_ru_path_all(self, tmp_path, monkeypatch, capsys):
        self._write_meta(tmp_path, "categories", "uk")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)

        [result] = self._run_main(monkeypatch, capsys, ["--all"])

        assert result["lang"] == "uk"


GOOD = {
    "ru": {
        "h1": "Шоколадные конфеты",
        "title": "Шоколадные конфеты — купить, цены | SweetCo",
        "description": (
            "Шоколадные конфеты в коробках и на развес: молочные, тёмные и с начинкой. "
            "Состав, вес и фасовка указаны в карточке товара."
        ),
        "keyword": "шоколадные конфеты",
    },
    "uk": {
        "h1": "Шоколадні цукерки",
        "title": "Шоколадні цукерки — купити, ціни | SweetCo",
        "description": (
            "Шоколадні цукерки в коробках і на вагу: молочні, темні та з начинкою. "
            "Склад, вага й фасування вказані в картці товару."
        ),
        "keyword": "шоколадні цукерки",
    },
}


@pytest.mark.parametrize("lang", ["ru", "uk"])
class TestVerdicts:
    """Verdict and exit code of main() on one category, RU and UK."""

    @pytest.fixture(autouse=True)
    def _root(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
        monkeypatch.chdir(tmp_path)
        self.monkeypatch, self.capsys = monkeypatch, capsys

    def _write(self, lang: str, clean: object = None, **changes) -> tuple[str, str]:
        """Write a good meta with ``changes`` (None drops h1) and its _clean.json."""
        base = Path("uk/categories/x" if lang == "uk" else "categories/x")
        good = {**GOOD[lang], **changes}
        meta = {"meta": {"title": good["title"], "description": good["description"]}}
        if good["h1"] is not None:
            meta["h1"] = good["h1"]
        if clean is None:
            clean = {"keywords": {"primary": [{"keyword": good["keyword"]}]}}
        paths = base / "meta" / "x_meta.json", base / "data" / "x_clean.json"
        for path, data in zip(paths, (meta, clean), strict=True):
            path.parent.mkdir(parents=True)
            text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
            path.write_text(text, encoding="utf-8")
        return str(paths[0]), str(paths[1])

    def _run(self, *argv: str) -> tuple[int, str]:
        from llm_keywords_pipeline.validate import meta

        self.monkeypatch.setattr("sys.argv", ["meta", *argv])
        with pytest.raises(SystemExit) as exc:
            meta.main()
        shown = self.capsys.readouterr()
        self.err = shown.err
        return exc.value.code, shown.out

    def test_good_meta_passes(self, lang):
        meta, clean = self._write(lang)

        assert self._run(meta, "--keywords", clean)[0] == 0
        assert self._run(meta)[0] == 0
        assert self._run("--all")[0] == 0

    @pytest.mark.parametrize(
        ("clean", "reason"),
        [
            ("{ broken", "Cannot load keywords file"),
            ({"keywords": {"primary": ["x"]}}, "x_clean.json: primary: must be {"),
            (
                {"keywords": {"primary": [], "supporting": [{"keyword": "x"}]}},
                "No main keyword in keywords file",
            ),
        ],
    )
    def test_keyword_source_without_main_keyword_fails(self, lang, clean, reason):
        meta, clean_path = self._write(lang, clean)

        for argv in ([meta, "--keywords", clean_path], ["--all"]):
            code, out = self._run(*argv)
            assert code == 2, out
            assert reason in out
            assert "H1 is empty" not in out

    @pytest.mark.parametrize("h1", ["", " ", None])
    @pytest.mark.parametrize(
        ("clean", "reason"),
        [
            ("{ broken", "Cannot load keywords file"),
            ({"keywords": {"primary": [{"keyword": ""}]}}, "No main keyword in keywords file"),
            ({"keywords": {"primary": [{"keyword": " "}]}}, "No main keyword in keywords file"),
        ],
    )
    def test_keyword_source_error_keeps_the_empty_h1_reason(self, lang, clean, reason, h1):
        meta, clean_path = self._write(lang, clean, h1=h1)

        for argv in ([meta, "--keywords", clean_path], ["--all"]):
            for tail in ([], ["--json"]):
                code, out = self._run(*argv, *tail)
                assert code == 2, out
                assert reason in out
                assert "H1 is empty or missing" in out

    @pytest.mark.parametrize("path", ["no_such.json", ""])
    def test_missing_keywords_file_fails(self, lang, path):
        meta, _ = self._write(lang)

        code, out = self._run(meta, "--keywords", path)

        assert code == 2, out
        assert "Cannot load keywords file" in out

    def test_meta_own_keywords_do_not_replace_a_broken_source(self, lang):
        meta, _ = self._write(lang)
        data = json.loads(Path(meta).read_text(encoding="utf-8"))
        data["keywords_in_content"] = {"primary": [GOOD[lang]["keyword"]]}
        Path(meta).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        assert self._run(meta, "--keywords", "no_such.json")[0] == 2

    @pytest.mark.parametrize("tail", [[], ["--json"]])
    def test_keywords_flag_without_value_is_a_launch_error(self, lang, tail):
        meta, _ = self._write(lang)

        code, out = self._run(meta, "--keywords", *tail)

        assert (code, out) == (2, "")
        assert "argument --keywords: expected one argument" in self.err

    @pytest.mark.parametrize(
        ("argv", "reason"),
        [
            (["{meta}", "{clean}"], "unrecognized arguments"),
            (["{meta}", "--keyword", "{clean}"], "unrecognized arguments: --keyword"),
            (["{meta}", "--keywords", "{clean}", "--lang"], "--lang: expected one argument"),
            (["{meta}", "--all"], "either a meta file or --all"),
            (["--json"], "either a meta file or --all"),
            (["--all", "--keywords", "{clean}"], "not --keywords"),
        ],
    )
    def test_wrong_arguments_are_a_launch_error(self, lang, argv, reason):
        meta, clean = self._write(lang)

        code, out = self._run(*[arg.format(meta=meta, clean=clean) for arg in argv])

        assert (code, out) == (2, "")
        assert reason in self.err

    def test_options_may_stand_before_the_file(self, lang):
        meta, clean = self._write(lang)

        assert self._run("--keywords", clean, meta)[0] == 0

    @pytest.mark.parametrize(
        ("body", "reason"),
        [
            ('["x"]', 'the file must be an object, not ["x"]'),
            ('{"h1": "x", "meta": null}', "meta must be an object, not null"),
            ('{"h1": "x", "meta": {"title": null}}', "meta.title must be a string, not null"),
            ('{"h1": "x", "meta": {"description": 5}}', "meta.description must be a string, not 5"),
            ('{"h1": 5, "meta": {}}', "h1 must be a string, not 5"),
            ('{"h1": null, "meta": {}}', "h1 must be a string, not null"),
            ('{"h1": 0, "meta": {}}', "h1 must be a string, not 0"),
            ('{"h1": false, "meta": {}}', "h1 must be a string, not false"),
            ('{"h1": [], "meta": {}}', "h1 must be a string, not []"),
            ('{"h1": {}, "meta": {}}', "h1 must be a string, not {}"),
        ],
    )
    def test_wrong_type_is_named_and_all_goes_on(self, lang, body, reason):
        meta, clean = self._write(lang)
        broken = Path(meta).parents[2] / "a" / "meta" / "a_meta.json"
        broken.parent.mkdir(parents=True)
        broken.write_text(body, encoding="utf-8")

        code, out = self._run(str(broken), "--keywords", clean)
        assert code == 2
        assert f"File: {broken}\n" in out
        assert reason in out

        code, out = self._run(str(broken), "--keywords", clean, "--json")
        assert code == 2
        result = json.loads(out)
        assert result["file"] == str(broken)
        assert result["errors"] == [f"Wrong meta file: {reason}"]

        code, out = self._run("--all")
        assert code == 2
        assert f"❌ {broken}\n   Wrong meta file: {reason}\n" in out
        assert f"✅ {meta}\n" in out

    def test_wrong_type_of_own_keywords_is_a_fail(self, lang):
        meta, _ = self._write(lang)
        data = json.loads(Path(meta).read_text(encoding="utf-8"))
        data["keywords_in_content"] = {"primary": [5]}
        Path(meta).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        code, out = self._run(meta)

        assert code == 2
        assert "Cannot read keywords_in_content" in out

    @pytest.mark.parametrize("field", ["title", "description", "h1"])
    @pytest.mark.parametrize(
        ("phrase", "hit", "code"),
        [
            ({"ru": "Roshen", "uk": "Roshen"}, "BRAND «roshen»", 1),
            ({"ru": "в Харькове", "uk": "у Харкові"}, ("«харьков»", "«харків»"), 1),
            ({"ru": "Безусловно", "uk": "Безумовно"}, "AI_FLUFF", 1),
            (
                {"ru": "с широким ассортиментом", "uk": "з широким асортиментом"},
                "STRICT_BLACKLIST «широким ас",
                2,
            ),
        ],
    )
    def test_bans_of_the_text_hold_for_each_field(self, lang, field, phrase, hit, code):
        Path("project.toml").write_text('[blacklist]\nbrands = ["Roshen"]\n', encoding="utf-8")
        value = GOOD[lang][field].replace(" | SweetCo", "") + f" {phrase[lang]}"
        meta, clean = self._write(lang, **{field: value})
        hit = hit if isinstance(hit, str) else hit[lang == "uk"]

        for argv in ([meta, "--keywords", clean], ["--all"]):
            result, out = self._run(*argv)
            assert result == code, out
            assert re.search(rf"^   (?:✗ )?{field}: .*{re.escape(hit)}", out, re.M), out

    def test_phrases_allow_holds_for_the_meta(self, lang):
        phrase = {"ru": "широкий ассортимент", "uk": "широкий асортимент"}[lang]
        meta, clean = self._write(lang, h1=f"{GOOD[lang]['h1']}, {phrase}")
        assert self._run(meta, "--keywords", clean)[0] == 2

        Path("project.toml").write_text(
            f'[blacklist]\nphrases_allow = ["{phrase}"]\n', encoding="utf-8"
        )
        load_project.cache_clear()

        assert self._run(meta, "--keywords", clean)[0] == 0

    def test_all_fails_a_meta_without_clean_json(self, lang):
        meta, clean = self._write(lang)
        Path(clean).rename(Path(clean).with_name("x.json"))

        code, out = self._run("--all")

        assert code == 2, out
        assert f"❌ {meta}\n   Cannot load keywords file" in out
        assert "x_clean.json" in out

    def test_all_without_files_and_other_launch_errors_exit_2(self, lang):
        assert self._run("--all", "--lang", lang)[0] == 2
        assert self._run()[0] == 2
        assert self._run("x.json", "--lang", f"{lang}x")[0] == 2

    @pytest.mark.parametrize(("length", "code"), [(160, 0), (161, 1)])
    def test_description_over_the_limit_warns(self, lang, length, code):
        text = GOOD[lang]["description"].ljust(length, "а")
        meta, clean = self._write(lang, description=text)

        assert self._run(meta, "--keywords", clean)[0] == code

    @pytest.mark.parametrize("h1", ["", " ", None])
    def test_empty_h1_fails_with_the_reason(self, lang, h1):
        meta, clean = self._write(lang, h1=h1)

        for argv in ([meta, "--keywords", clean], [meta], ["--all"]):
            code, out = self._run(*argv)
            assert code == 2, out
            assert "H1 is empty or missing" in out

    def test_h1_mismatch_warns_with_the_reason(self, lang):
        meta, clean = self._write(lang, h1="Мармелад")

        for argv in ([meta, "--keywords", clean], ["--all"]):
            code, out = self._run(*argv)
            assert code == 1, out
            assert f"H1 'Мармелад' не містить '{GOOD[lang]['keyword']}'" in out

    def test_colon_without_space_fails(self, lang):
        title = GOOD[lang]["title"].replace(" — ", " 1:10 — ")
        meta, clean = self._write(lang, title=title)

        code, out = self._run(meta, "--keywords", clean)

        assert code == 2, out
        assert "Contains colon" in out

    def test_title_length_counts_the_brand_suffix(self, lang):
        """30-60 chars with the suffix: 60 pass, 61 warn; the part before it is below 60."""
        head = GOOD[lang]["title"].split(" | ")[0].ljust(50, "а")
        for brand, code in (("SweetCo", 0), ("SweetCo1", 1)):
            title = f"{head} | {brand}"
            assert len(title) == 60 + code
            meta = Path(f"{brand}.json")
            data = {"h1": GOOD[lang]["h1"], "meta": {**GOOD[lang], "title": title}}
            meta.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            assert self._run(str(meta), "--lang", lang)[0] == code

    def test_short_title_passes_with_its_suffix(self, lang):
        title = f"{GOOD[lang]['h1']} | SweetCo Trade"
        assert len(title.split(" | ")[0]) < 30 <= len(title)
        meta, clean = self._write(lang, title=title)

        assert self._run(meta, "--keywords", clean)[0] == 0


@pytest.mark.parametrize(
    ("text", "passed"),
    [
        ("Быстрорастворимый кофе", True),
        ("Швидкорозчинна кава", True),
        ("Доставим быстро", False),
        ("Швидко доставимо", False),
    ],
)
def test_fluff_adverb_is_a_whole_word(text, passed):
    from llm_keywords_pipeline.validate.meta import validate_description, validate_title

    for result in (validate_title(text), validate_description(text)):
        assert result["checks"]["no_fluff"]["passed"] is passed
