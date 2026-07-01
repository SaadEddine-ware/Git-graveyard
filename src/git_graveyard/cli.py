"""Command-line interface for git-graveyard."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from git_graveyard import __version__
from git_graveyard.analyzer import Graveyard
from git_graveyard.reporters import report_html, report_json, report_txt


def main(argv: list[str] | None = None) -> int:
    """Main entry point for the `git-graveyard` CLI command."""
    parser = argparse.ArgumentParser(
        prog="git-graveyard",
        description="Git Graveyard — find abandoned branches, dead code, and forgotten work",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
examples:
  git-graveyard                        Analyze current repo
  git-graveyard /path/to/repo          Analyze specific repo
  git-graveyard . -o report.html       Custom output file
  git-graveyard . -f json              JSON output
  git-graveyard . --stale-days 60      Custom stale threshold
""",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Path to git repository (default: current directory)",
    )
    parser.add_argument("-o", "--output", default="graveyard.html", help="Output file")
    parser.add_argument(
        "-f",
        "--format",
        choices=["json", "txt", "html"],
        default="html",
        help="Output format (default: html)",
    )
    parser.add_argument("--stale-days", type=int, default=30, help="Days before branch is stale")
    parser.add_argument("--abandoned-days", type=int, default=90, help="Days before branch is abandoned")
    parser.add_argument("--no-parallel", action="store_true", help="Disable parallel analysis")
    parser.add_argument("--sandbox", help="Restrict git commands to this directory")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    args = parser.parse_args(argv)

    # Configure logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(message)s", stream=sys.stderr)

    config = {
        "stale_days": args.stale_days,
        "abandoned_days": args.abandoned_days,
        "parallel": not args.no_parallel,
        "max_workers": 4,
        "dead_code_patterns": ["TODO", "FIXME", "HACK", "XXX"],
    }

    try:
        graveyard = Graveyard(args.path, config=config)

        if args.sandbox:
            from git_graveyard.git import GitClient
            graveyard.client = GitClient(cwd=args.path, sandbox=args.sandbox)

        graveyard.analyze()

        if args.format == "html":
            graveyard.save(args.output)
        elif args.format == "json":
            print(report_json(graveyard))
        elif args.format == "txt":
            print(report_txt(graveyard))

        return 0

    except ValueError as exc:
        print(f"[!] Error: {exc}", file=sys.stderr)
        return 1
    except PermissionError as exc:
        print(f"[!] Permission denied: {exc}", file=sys.stderr)
        return 1
    except TimeoutError as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
