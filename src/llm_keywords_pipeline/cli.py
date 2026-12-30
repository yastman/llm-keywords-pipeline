"""The single entry point: uv run llm-keywords <command>."""

import argparse
import importlib
import sys

from llm_keywords_pipeline.core.project import (
    ProjectConfigError,
    exit_on_broken_project,
    get_project,
    only_language,
)

# Fix Windows encoding
if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")


# subcommand -> (module whose main() takes the arguments after it, its line in --help)
STEPS = {
    "clean": ("sync.clean_export", "find duplicate keywords in a raw export"),
    "sync": ("sync.semantics", "write the master CSV into the _clean.json files"),
    "merge": ("sync.merge_master", "rebuild the master CSV from the _clean.json files"),
    "volumes": ("sync.update_volume", "update keyword volumes from the volume export"),
    "synonyms": ("core.synonyms", "report or remove near-duplicate keywords"),
    "duplicates": ("analyze.duplicates", "list duplicate keywords of each category"),
    "brief": ("analyze.category", "print keyword groups and the coverage target"),
    "meta": ("generate.all_meta", "write meta drafts from a template"),
    "published": ("validate.published", "compare a published page with its files"),
    "links": ("validate.links", "list categories no text links to and links to correct"),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords", description="Keywords in, checked category texts and meta out"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_, text) in STEPS.items():
        commands.add_parser(name, help=text)
    check = commands.add_parser(
        "check",
        help="run every check of one page",
        description="Run every check of one page. Exit codes: 0 PASS, 1 WARNING, 2 FAIL.",
    )
    check.add_argument("slug", help="Category slug")
    lang = only_language()
    try:
        get_project()
        required = lang is None
    except ProjectConfigError:
        required = False  # main() reports the broken file, after --help had its turn
    check.add_argument(
        "--lang",
        choices=["ru", "uk"],
        default=lang,
        required=required,
        help="Language of the page; optional when [project] languages lists one",
    )
    return parser


def main(argv: list[str] | None = None) -> int | None:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in STEPS:
        # Imported here: the modules read project.toml and the data root at import
        module = importlib.import_module(f"llm_keywords_pipeline.{STEPS[argv[0]][0]}")
        return module.main(argv[1:])
    args = build_parser().parse_args(argv)
    exit_on_broken_project()
    # analyze.category reads project.toml at import
    from llm_keywords_pipeline.validate.page import check_page

    return check_page(args.slug, args.lang)


if __name__ == "__main__":
    raise SystemExit(main())
