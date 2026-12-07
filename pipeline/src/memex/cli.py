"""The `memex` command line. `memex daily` fetches the seed feeds, grades what is new and stores it."""
import argparse
import sys
from collections import Counter

MAX_REASONS_SHOWN = 3


def _daily(args: argparse.Namespace) -> None:
    from memex.daily import run_feed
    from memex.db.store import Store

    report = run_feed(args.feed, days=args.days, per_source_cap=args.cap, max_docs=args.max_docs, archive_per_run=args.archive,
                      refresh=args.refresh, store=Store())
    print(f"\n{len(report.items)} articles graded in {report.seconds:.0f}s | skipped {dict(report.skipped) or 'none'} | "
          f"model errors {len(report.llm_errors)} | feed errors {report.feed_errors or 'none'} | usage {report.usage}")
    if report.llm_errors:  # the count alone hides the cause; show each distinct reason once
        print(f"\n{len(report.llm_errors)} model calls failed. Reasons (first {MAX_REASONS_SHOWN} distinct):")
        for reason, n in Counter(msg for _, msg in report.llm_errors).most_common(MAX_REASONS_SHOWN):
            print(f"  x{n}: {reason}")
        print("These articles were not marked as seen, so the next run tries them again.")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    parser = argparse.ArgumentParser(prog="memex")
    sub = parser.add_subparsers(dest="cmd", required=True)

    daily = sub.add_parser("daily", help="fetch the seed feeds, grade what is new and store it")
    daily.add_argument("--feed", default="engineering")
    daily.add_argument("--days", type=int, default=3, help="only entries from the last N days")
    daily.add_argument("--cap", type=int, default=5, help="max new entries per source per run")
    daily.add_argument("--max-docs", type=int, default=60, help="max documents per run")
    daily.add_argument("--archive", type=int, default=1, help="old posts to resurface per run from blogs silent for 90+ days (0 = none)")
    daily.add_argument("--refresh", action="store_true", help="grade items already seen in the window again (after a prompt change)")
    daily.set_defaults(func=_daily)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
