"""Give admitted articles without a word count one, by fetching their page again. No Claude calls.

The articles graded before the word_count column existed (8 December 2026) have none, so the app shows them as a
4-minute read and the ranker expects 4 minutes of reading (rank/engagement.py). This fetches each page with the same
rules as the daily job (sources/article.py: robots.txt respected, paywalls skipped, a 403 or 429 means skip) and stores
daily.word_count of the extracted text, which is what the job stores for a new article. Sources graded on the text the
hub gives (no_fetch: arXiv, Hugging Face papers) are left alone, since the job never fetches their pages; so is any page
that cannot be read now. Both keep the 4-minute default.

From pipeline/, with DATABASE_URL in .env:
    python -I scripts/backfill_word_counts.py --dry-run    # how many would be fetched, nothing written
    python -I scripts/backfill_word_counts.py              # fetch and store; prints counts only
Running it again touches only the articles still without a count.
"""
import argparse
import time
from collections import Counter

import httpx

from memex.config import settings
from memex.daily import word_count
from memex.db.pg_store import connect
from memex.sources.article import USER_AGENT, fetch_article
from memex.sources.registry import SOURCES

PAUSE_S = 1.0  # between page requests, to stay gentle with publishers


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="count what would be fetched; fetch and write nothing")
    args = ap.parse_args()
    no_fetch = {s.id for s in SOURCES if s.no_fetch}
    with connect(settings.database_url) as conn:
        rows = conn.execute("select id, url, source_id from articles where state = 'admitted' and word_count is null"
                            " order by id").fetchall()
        todo = [(i, url) for i, url, src in rows if src not in no_fetch]
        print(f"{len(rows)} admitted articles without a word count; {len(rows) - len(todo)} from sources whose pages "
              f"are never fetched stay at the default; {len(todo)} to fetch.")
        if args.dry_run or not todo:
            return
        outcomes: Counter[str] = Counter()
        robots: dict = {}
        with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=25, follow_redirects=True) as client:
            for n, (article_id, url) in enumerate(todo, 1):
                got = fetch_article(url, client, robots)
                outcomes[got.reason] += 1
                if got.text is not None:
                    conn.execute("update articles set word_count = %s where id = %s and word_count is null",
                                 (word_count(got.text), article_id))
                if n % 10 == 0:
                    print(f"  {n}/{len(todo)} fetched")
                time.sleep(PAUSE_S)
        print("Done: " + ", ".join(f"{k} {v}" for k, v in outcomes.most_common()))


if __name__ == "__main__":
    main()
