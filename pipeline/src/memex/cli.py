"""The `memex` command line.

`memex daily` is the daily job (ingest.py): every feed, the old pipeline's ungraded articles, back-dated picks and
feed discovery, within the day's Claude budget, stored in Postgres when DATABASE_URL is set. `--feed NAME` runs one feed
instead, with no budget unless `--max-calls` gives one. `--dry-run` reports what a run would do and changes nothing.
`memex grade URL` grades one article and prints the result without storing it (to check the prompt or the model by hand).
`memex migrate` applies supabase/migrations to the DATABASE_URL database.
`memex import OLD_DB` copies the old pipeline's SQLite database into that database, once."""
import argparse
import os
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

MAX_REASONS_SHOWN = 3


def _database_url() -> str:
    from memex.config import settings

    if not settings.database_url:
        sys.exit("DATABASE_URL is not set. Put the Supabase Session pooler string in pipeline/.env (see README).")
    return settings.database_url


def _check_auth() -> None:
    """Stop before any work when Claude is not on the subscription. Prints only the method, never the account."""
    from memex.summarize.backend import ClaudeCliBackend, LLMError

    token = "".join(os.getenv("CLAUDE_CODE_OAUTH_TOKEN", "").split())
    if token and not token.startswith("sk-ant-oat"):  # never print any of it: the log is public
        sys.exit("Claude is not ready: CLAUDE_CODE_OAUTH_TOKEN is not a setup-token (those start with sk-ant-oat01-)")
    try:
        status = ClaudeCliBackend().check_auth()
    except LLMError as e:
        sys.exit(f"Claude is not ready: {e}")
    print(f"Claude: signed in with {status['authMethod']}")


def _show_errors(llm_errors: list[tuple[str, str]]) -> None:
    if llm_errors:  # the count alone hides the cause; show each distinct reason once
        print(f"\n{len(llm_errors)} model calls failed. Reasons (first {MAX_REASONS_SHOWN} distinct):")
        for reason, n in Counter(msg for _, msg in llm_errors).most_common(MAX_REASONS_SHOWN):
            print(f"  x{n}: {reason}")
        print("These articles were not marked as seen, so the next run tries them again.")


def _daily(args: argparse.Namespace) -> None:
    import json

    from memex.config import database_url_problem, settings
    from memex.db.store import open_store

    if problem := database_url_problem(settings.database_url):
        sys.exit(f"The DATABASE_URL secret is not usable: {problem}")
    print("Pool:", f"Postgres at {urlsplit(settings.database_url).hostname}" if settings.database_url else "local SQLite file",
          "(dry run: nothing is written)" if args.dry_run else "")
    if not args.dry_run:
        _check_auth()
    if args.feed == "all":
        from memex.ingest import healthy, run_daily

        summary = run_daily(open_store(), dry_run=args.dry_run)
        print("\n" + json.dumps(summary, indent=2))
        if not args.dry_run and summary["stopped"]:
            sys.exit(f"The run failed: grading stopped, {summary['stopped']} (see docs/OPERATIONS.md, When the run fails).")
        if not args.dry_run and not healthy(summary):
            sys.exit("The run failed: no source could be read, or every grading call failed (see the errors above).")
        return
    from memex.daily import run_feed

    report = run_feed(args.feed, days=args.days, per_source_cap=args.cap, max_docs=args.max_docs, archive_per_run=args.archive,
                      max_calls=args.max_calls, dry_run=args.dry_run, refresh=args.refresh, store=open_store())
    verb = "would be graded" if args.dry_run else "graded"
    print(f"\n{len(report.items)} articles admitted, calls {verb} {dict(report.calls)}, {report.over_budget} over the budget,"
          f" in {report.seconds:.0f}s | skipped {dict(report.skipped) or 'none'} | model errors {len(report.llm_errors)} |"
          f" feed errors {report.feed_errors or 'none'} | usage {report.usage}")
    _show_errors(report.llm_errors)


def _grade(args: argparse.Namespace) -> None:
    import json

    from pydantic import ValidationError

    from memex.daily import url_key
    from memex.schemas import Document
    from memex.sources.article import fetch_article
    from memex.summarize.backend import LLMError
    from memex.summarize.checks import unverified_numbers
    from memex.summarize.grade import admit, grade_article

    fetched = fetch_article(args.url)
    if fetched.text is None:
        sys.exit(f"Could not use the page: {fetched.reason}")
    doc = Document(id=f"manual:{url_key(args.url)}", source_id="manual", source_type="page",
                   title=fetched.title or args.url, url=args.url, body_text=fetched.text)
    try:
        grade = grade_article(doc, model=args.model)
    except (LLMError, ValidationError) as e:
        sys.exit(f"Grading failed: {e}")
    print(json.dumps(grade.model_dump(mode="json"), indent=2, ensure_ascii=False))
    unverified = unverified_numbers(doc.body_text, f"{grade.summary_2_lines} {grade.why_it_matters}")
    if unverified:
        print(f"\nNumbers in the summary that the text does not support: {', '.join(unverified)}")
    from memex.embeddings import DomainGate, default_embed, gate_text

    gate = DomainGate(default_embed).score([gate_text(doc.title, doc.body_text[:1000])])[0]
    print(f"\nDomain gate, on the title and opening: closest topic {gate.topic}, margin {gate.margin:+.3f},"
          f" {'kept' if gate.passes else 'stopped'} (a daily run checks the title and feed snippet before fetching)")
    reason = admit(grade)
    print("\nAdmitted to the pool." if reason is None else f"\nKept out of the pool: {reason}")


def _migrate(args: argparse.Namespace) -> None:
    from memex.db.migrate import migrate
    from memex.db.pg_store import connect

    url = _database_url()
    with connect(url) as conn:
        applied = migrate(conn)
    host = urlsplit(url).hostname
    print(f"Applied to {host}: {', '.join(applied)}" if applied else f"{host} is up to date: no migration to apply.")


def _import(args: argparse.Namespace) -> None:
    from memex.db.legacy import import_legacy
    from memex.db.migrate import pending
    from memex.db.pg_store import connect

    if not args.old_db.is_file():
        sys.exit(f"No such file: {args.old_db}")
    with connect(_database_url()) as conn:
        if pending(conn):
            sys.exit("The database is missing tables: run `memex migrate` first.")
        try:
            report = import_legacy(args.old_db, conn)
        except ValueError as e:
            sys.exit(str(e))
    for table, found, added in report:
        print(f"{table:16} {found:5} in the old database, {added:5} added, {found - added:5} already there")


def _sources(args: argparse.Namespace) -> None:
    from collections import Counter

    from memex.db.store import open_store
    from memex.sources import discover

    store = open_store()
    if args.action == "sync":
        print(f"{discover.sync_registry(store)} registry sources added to the table.")
    elif args.action == "discover":
        added = discover.discover(store)
        for row in added:
            print(f"  probation: {row['id']:30} {row['url']}")
        print(f"{len(added)} new sources found.")
    elif args.action == "review":
        changes = discover.review(store)
        for sid, state, why in changes:
            print(f"  {sid:30} -> {state}: {why}")
        print(f"{len(changes)} discovered sources changed state.")
    else:
        rows = store.sources()
        print(dict(Counter((r["origin"], r["state"]) for r in rows)))
        for r in store.sources(origin="discovered"):
            print(f"  {r['state']:10} {r['id']:30} {r['url']}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    parser = argparse.ArgumentParser(prog="memex")
    sub = parser.add_subparsers(dest="cmd", required=True)

    daily = sub.add_parser("daily", help="the daily job: every feed within the day's Claude budget (or one feed with --feed)")
    daily.add_argument("--feed", default="all", help="all (the daily job, default) or one feed: engineering, markets, hubs, ...")
    daily.add_argument("--dry-run", action="store_true", help="fetch the feeds and run the free checks; fetch no page, call no"
                       " model, write nothing, and report what a run would grade")
    one = daily.add_argument_group("one feed (--feed NAME); the daily job sets these itself")
    one.add_argument("--days", type=int, default=3, help="only entries from the last N days")
    one.add_argument("--cap", type=int, default=5, help="max new entries per source per run")
    one.add_argument("--max-docs", type=int, default=60, help="max documents looked at per run")
    one.add_argument("--max-calls", type=int, help="max grading calls (default: no limit)")
    one.add_argument("--archive", type=int, default=1, help="back-dated posts to resurface per run: older posts of any feed, and Hacker News evergreen (0 = none)")
    one.add_argument("--refresh", action="store_true", help="grade items already seen in the window again (after a prompt change)")
    daily.set_defaults(func=_daily)

    grade = sub.add_parser("grade", help="grade one article and print the result without storing it")
    grade.add_argument("url")
    grade.add_argument("--model", help="model id or alias (default: GRADE_MODEL, claude-haiku-5-5)")
    grade.set_defaults(func=_grade)

    migrate = sub.add_parser("migrate", help="apply supabase/migrations to the DATABASE_URL database")
    migrate.set_defaults(func=_migrate)

    imp = sub.add_parser("import", help="copy the old pipeline's SQLite database into the DATABASE_URL database, once")
    imp.add_argument("old_db", type=Path, help="the old pipeline's SQLite file (opened read-only)")
    imp.set_defaults(func=_import)

    srcs = sub.add_parser("sources", help="the sources table: sync the registry, discover feeds, review, list")
    srcs.add_argument("action", choices=["sync", "discover", "review", "list"])
    srcs.set_defaults(func=_sources)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
