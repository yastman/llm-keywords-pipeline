"""The single entry point: uv run llm-keywords <command>."""

import argparse
import sys

from llm_keywords_pipeline.core.project import exit_on_broken_project

# Fix Windows encoding
if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uv run llm-keywords", description="Keywords in, checked category texts and meta out"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "check",
        help="run every check of one page",
        description="Run every check of one page. Exit codes: 0 PASS, 1 WARNING, 2 FAIL.",
    )
    check.add_argument("slug", help="Category slug")
    check.add_argument("--lang", choices=["ru", "uk"], required=True, help="Language of the page")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    exit_on_broken_project()
    # analyze.category reads project.toml at import
    from llm_keywords_pipeline.validate.page import check_page

    return check_page(args.slug, args.lang)


if __name__ == "__main__":
    raise SystemExit(main())
