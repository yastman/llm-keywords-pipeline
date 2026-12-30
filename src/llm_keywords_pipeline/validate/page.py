"""Every check of one page of the data root, with one verdict. Read-only."""

import io
import re
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path

from llm_keywords_pipeline.analyze.category import analyze_category
from llm_keywords_pipeline.audit import ner_brands, water
from llm_keywords_pipeline.core import config
from llm_keywords_pipeline.core.clean_json import keyword_groups, main_keyword, read_clean_json
from llm_keywords_pipeline.core.keywords import KeywordMatcher
from llm_keywords_pipeline.core.project import get_project
from llm_keywords_pipeline.core.text import clean_markdown, extract_h1, strip_front_matter
from llm_keywords_pipeline.validate import (
    content,
    density,
    meta,
    seo,
    sources,
    structural,
    uniqueness,
)
from llm_keywords_pipeline.validate.published import normalize

VERDICTS = ("PASS", "WARNING", "FAIL")  # the index is the exit code
OWN_LETTERS = {"ru": "ёъыэ", "uk": "іїєґ"}  # not in the alphabet of the other language


def _libraries(lang: str) -> tuple[str, ...]:
    """Libraries without which a check falls back to a weaker one and can still pass."""
    return ("natasha", "pymarkdown", "pymorphy3", f"pymorphy3_dicts_{lang}", "snowballstemmer")


def _other_language(what: str, text: str, lang: str) -> bool:
    """True, with a message, when more words have letters of the other language than of lang.

    Different words are counted: a brand such as «Світоч» in each field of a meta is one word.
    """
    words = set(re.findall(r"\w+", text.lower()))
    count = {
        name: sum(not set(letters).isdisjoint(word) for word in words)
        for name, letters in OWN_LETTERS.items()
    }
    other = "ru" if lang == "uk" else "uk"
    if count[other] <= count[lang]:
        return False
    print(f"⚠️  Language of the {what}: looks like {other}, the page is {lang}")
    return True


def _content(text: Path, keyword: str, slug: str, lang: str) -> str:
    keywords = analyze_category(slug, lang)["keywords"]
    results = content.validate_content(
        str(text),
        keyword,
        core_keywords=keywords["core_keywords"],
        commercial_keywords=keywords["commercial_keywords"],
        lang=lang,
    )
    if "error" in results:
        raise ValueError(results["error"])
    content.print_results(results, footer=False)
    overall = results["summary"]["overall"]
    # validate_content passes a page whose quality part broke
    broken = any(
        part["overall"] == "ERROR" for part in results["checks"].values() if "overall" in part
    )
    body = strip_front_matter(text.read_text(encoding="utf-8"))
    warned = _other_language("text", body, lang) or broken
    return "WARNING" if warned and overall == "PASS" else overall


def _meta(meta_file: Path, clean: Path, text: Path, lang: str) -> str:
    results = meta.validate_meta_file(str(meta_file), str(clean), lang=lang)
    meta.print_results(results, footer=False)
    if results["errors"]:
        return results["overall"]
    fields = [results[name]["value"] for name in ("title", "description", "h1")]
    warned = _other_language("meta", " ".join(fields), lang)
    h1 = extract_h1(strip_front_matter(text.read_text(encoding="utf-8")))
    # No H1 at all is a finding of validate.content or validate.meta
    if h1 and fields[2] and normalize(clean_markdown(h1)) != normalize(clean_markdown(fields[2])):
        print(f"⚠️  H1 differs: meta «{fields[2]}», text «{h1}»")
        warned = True
    return "WARNING" if warned and results["overall"] == "PASS" else results["overall"]


def _uniqueness(page: Path, lang: str) -> str:
    """Only the pairs that name the page; the command itself compares all pages."""
    this = uniqueness.load_category(page, lang)
    levels = []
    for path in sorted(page.parent.glob("*/")):
        if path.name == page.name:
            continue
        other = uniqueness.load_category(path, lang)
        if other["cleared"]:
            print(f"⚠️  {other['cleared']}: no keywords, not compared by them")
        for level, what in uniqueness.compare(this, other):
            levels.append(level)
            print(f"{level} [{lang}] {page.name} / {path.name}: same {what}")
    return "FAIL" if "FAIL" in levels else "WARNING" if levels else "PASS"


def _structural(slug: str, lang: str) -> str:
    result = structural.check_category(slug, lang)
    print("\n".join([result["status"], *result["issues"]]))
    return "PASS" if result["status"] == "OK" else "FAIL"


def _numbers(text: Path, keyword: str, data: dict, lang: str) -> str:
    """What the page owner needs whatever the verdicts are: report values, commercial phrases."""
    body = strip_front_matter(text.read_text(encoding="utf-8"))
    main = density.check_keyword_density(body, keyword, lang)
    print(f"main keyword «{keyword}»: {main['exact_density']:.2f}% {main['status']}")
    if metrics := water.calculate_metrics(text, lang):
        print(f"water: {metrics['water_percent']:.1f}%")
        print(f"classic nausea: {metrics['classic_nausea']:.2f}")
        print(f"academic nausea: {metrics['academic_nausea']:.1f}%")
    commercial = dict.fromkeys(
        kw["keyword"]
        for group, entries in keyword_groups(data).items()
        for kw in entries
        if group == "commercial" or kw.get("use_in") == "meta_only"
    )
    matcher = KeywordMatcher(lang)
    if found := [phrase for phrase in commercial if matcher.match_exact(phrase, body)]:
        print(f"\nTake out of the text (`commercial` or `use_in: meta_only`): {', '.join(found)}")
    return "PASS"


def _run(check: Callable[[], str]) -> tuple[str, str]:
    """Verdict and output of a check; one that stops or raises is a FAIL."""
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        try:
            verdict = check()
        except SystemExit:
            verdict = "FAIL"
        except Exception as exc:
            print(f"❌ {type(exc).__name__}: {exc}")
            verdict = "FAIL"
    return verdict, out.getvalue()


def check_page(slug: str, lang: str) -> int:
    """Print the verdicts, the numbers, commercial phrases in the text, output of non-PASS checks."""
    if missing := [name for name in _libraries(lang) if find_spec(name) is None]:
        print(f"❌ Not installed: {', '.join(missing)}; run `uv sync`")
        return 2

    root = config.PROJECT_ROOT / "uk" if lang == "uk" else config.PROJECT_ROOT
    page = root / "categories" / slug
    text = page / "content" / f"{slug}_{lang}.md"
    meta_file = page / "meta" / f"{slug}_meta.json"
    clean = page / "data" / f"{slug}_clean.json"
    if absent := [path for path in (text, meta_file, clean) if not path.is_file()]:
        for path in absent:
            print(f"❌ File not found: {path}")
        return 2
    try:
        data = read_clean_json(clean)
        keyword = (main_keyword(data) or {}).get("keyword")
    except (OSError, ValueError) as exc:
        print(f"❌ {exc}")
        return 2
    if not keyword:
        print(f"❌ {clean}: no main keyword")
        return 2

    file = str(text)
    density_args = [file, "--slug", slug, "--with-keywords", slug, "--lang", lang]
    checks: dict[str, Callable[[], str]] = {
        "check-seo": lambda: VERDICTS[seo.main([file, keyword], footer=False)],
        "density": lambda: VERDICTS[density.main(density_args, footer=False)],
        "audit-brands": lambda: VERDICTS[ner_brands.analyze_file(file, footer=False)],
        "audit-water": lambda: water.water_verdict(file, lang=lang),
        "validate.content": lambda: _content(text, keyword, slug, lang),
        "validate.meta": lambda: _meta(meta_file, clean, text, lang),
        "validate.uniqueness": lambda: _uniqueness(page, lang),
        "validate.sources": lambda: VERDICTS[
            sources.main([file, "--meta", str(meta_file)], footer=False)
        ],
    }
    if get_project().l2_forbidden:
        checks["validate.structural"] = lambda: _structural(slug, lang)

    results = {name: _run(check) for name, check in checks.items()}
    for name, (verdict, _) in results.items():
        print(f"{name:<20} -> {verdict}")
    _, numbers = _run(lambda: _numbers(text, keyword, data, lang))
    print(f"\nNumbers:\n{numbers.strip()}")
    for name, (verdict, output) in results.items():
        # On PASS validate.uniqueness prints only the categories with no keywords
        if verdict != "PASS" or (name == "validate.uniqueness" and output):
            print(f"\n##### {name}: {verdict}\n{output.strip()}")
    code = max(VERDICTS.index(verdict) for verdict, _ in results.values())
    print(f"\nRESULT: {VERDICTS[code]} ({slug}, {lang})")
    return code
