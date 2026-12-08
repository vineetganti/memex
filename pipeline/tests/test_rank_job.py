"""The daily job's learn-and-pick step (rank/job.py, db/readers.py) on Postgres: two mornings with reading in between, a
second run on the same day, Clear, Reset and the seed. Runs only with TEST_DATABASE_URL (README)."""
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from memex.db.pg_store import PgStore
from memex.rank.job import learn_and_pick
from memex.schemas import Grade

READER = "6f1c2a8e-0b4d-4c3e-9a57-2d8e1f0c7b31"  # fixed: it seeds the random draws, so every run picks the same
DAY1 = datetime(2026, 12, 20, 23, 30, tzinfo=UTC)  # 05:00 IST on 21 December
DAY2 = DAY1 + timedelta(days=1)
TOPICS = ["databases", "indian-markets", "space-astronomy", "ai-agents", "security", "energy"]


def centre(topic):
    v = np.zeros(384, dtype=np.float32)
    k = TOPICS.index(topic) * 20
    v[k:k + 4] = 1
    return v / np.linalg.norm(v)


@pytest.fixture
def pg(pg_conn, pg_url):
    pg_conn.execute("insert into auth.users (id) values (%s)", (READER,))
    pg_conn.execute("update readers set created_at = %s", (DAY1 - timedelta(hours=1),))  # the seed fades from here
    store = PgStore(pg_url)
    rng = np.random.default_rng(0)
    for t in TOPICS:
        for j in range(15):
            url = f"https://{t}.dev/{j}"
            grade = Grade(domain="systems", topics=[t], category="core_engineering", type="article", quality=3 + j % 3,
                          confidence="high", is_promotional=False, breakthrough=False, open_source=False, highlight_note="",
                          summary_2_lines="s", why_it_matters="w", doc_id=url, source=f"{t}-src{j % 4}", title=f"{t} {j}", url=url)
            v = centre(t) + rng.normal(0, 0.03, 384).astype(np.float32)
            published = (DAY1 - timedelta(days=(1, 2, 3, 20, 40)[j % 5], hours=j)).isoformat()
            store.save_article(url_key=f"{t}{j}", grade=grade, published=published, unverified=[], state="admitted",
                               reason=None, via="seed", embedding=v / np.linalg.norm(v), word_count=2300)
    yield store
    store.close()


def cards(conn, day):
    return conn.execute("select f.position, f.article_id, f.slot, a.topics[1], f.why->>'text' from feed_items f"
                        " join articles a on a.id = f.article_id where f.feed_date = %s order by f.position",
                        (day.date() + timedelta(days=1) if day.hour >= 18 else day.date(),)).fetchall()


def read(conn, article_id, active_s, depth, at):
    conn.execute("insert into reads (id, reader_id, article_id, opened_at, closed_at, active_ms, max_depth)"
                 " values (%s, %s, %s, %s, %s, %s, %s)",
                 (str(uuid.uuid4()), READER, article_id, at, at + timedelta(seconds=active_s), active_s * 1000, depth))


def test_two_mornings_learn_from_the_reading_in_between(pg, pg_conn):
    first = learn_and_pick(pg, DAY1, log=lambda m: None)
    assert first == {"readers": 1, "cards": [10], "learned_from": [0], "skipped_today": 0, "days_checked": 0}
    day1 = cards(pg_conn, DAY1)
    assert Counter(c[2] for c in day1) == {"fresh": 6, "backdated": 3, "explore": 1}
    assert learn_and_pick(pg, DAY1 + timedelta(hours=2), log=lambda m: None)["skipped_today"] == 1  # same day: unchanged
    assert cards(pg_conn, DAY1) == day1

    at = DAY1 + timedelta(hours=4)
    db = [c for c in day1 if c[3] == "databases"]
    mk = [c for c in day1 if c[3] == "indian-markets"]
    assert db and mk
    for i, c in enumerate(db + mk):  # one after another, as a person reads
        read(pg_conn, c[1], 600 if c in db else 3, 0.95 if c in db else 0.05, at + timedelta(minutes=11 * i))
    second = learn_and_pick(pg, DAY2, log=lambda m: None)
    assert second["cards"] == [10] and second["learned_from"][0] >= len(db) + len(mk)
    assert second["days_checked"] == 1  # 21 December's reading window closed at 05:00 on the 22nd
    looked, counted = pg_conn.execute("select looked, counted from reading_days where shown = 10").fetchone()
    assert (looked, counted) == (len(db), False)  # the markets bounces and the unopened cards had no fair look
    day2 = cards(pg_conn, DAY2)
    assert not {c[1] for c in day2} & {c[1] for c in day1}  # never shown twice
    def count(day, topic):
        return sum(c[3] == topic for c in day if c[2] != "explore")

    assert count(day2, "databases") == 3  # as many as one topic may have (MAX_PER_TOPIC)
    assert count(day2, "databases") >= count(day1, "databases")
    assert count(day2, "indian-markets") <= len(mk)  # bounced on: no more than day 1 showed (explore card included)
    assert any(c[4].startswith("Close to “databases") for c in day2)
    note = pg_conn.execute("select leans_toward, yesterday from feed_notes where feed_date = %s", (day2_date(),)).fetchone()
    assert note[0][:1] == ["databases"]
    assert note[1]["shown"] == 10 and note[1]["opened"] == len(db) + len(mk) and note[1]["finished"] == len(db)
    kinds = dict(pg_conn.execute("select kind, count(*) from taste_points group by kind").fetchall())
    assert kinds.get("interest", 0) >= 1 and kinds.get("focus") == 1 and kinds.get("avoid") == 1
    e = dict(pg_conn.execute("select article_id, e from engagement").fetchall())
    assert all(e[c[1]] == 1.0 for c in db) and all(e[c[1]] == -0.5 for c in mk)


def day2_date():
    return (DAY2 + timedelta(hours=6)).date()


def test_clearing_adds_no_cards_and_counts_against_the_unopened_ones(pg, pg_conn):
    learn_and_pick(pg, DAY1, log=lambda m: None)
    day1 = cards(pg_conn, DAY1)
    read(pg_conn, day1[0][1], 600, 0.95, DAY1 + timedelta(hours=1))
    pg_conn.execute("insert into clears (reader_id, feed_date, cleared_at) values (%s, %s, %s)",
                    (READER, (DAY1 + timedelta(hours=6)).date(), DAY1 + timedelta(hours=2)))
    learn_and_pick(pg, DAY1 + timedelta(hours=3), log=lambda m: None)
    assert cards(pg_conn, DAY1) == day1  # no replacements: new cards come tomorrow
    e = dict(pg_conn.execute("select article_id, e from engagement").fetchall())
    assert e[day1[0][1]] == 1.0 and all(e[c[1]] == pytest.approx(-0.1) for c in day1[1:])


def test_after_a_reset_the_reading_before_it_is_ignored(pg, pg_conn):
    learn_and_pick(pg, DAY1, log=lambda m: None)
    day1 = cards(pg_conn, DAY1)
    read(pg_conn, day1[0][1], 600, 0.95, DAY1 + timedelta(hours=1))
    pg_conn.execute("update readers set taste_reset_at = %s, use_seed = false", (DAY1 + timedelta(hours=2),))
    learn_and_pick(pg, DAY2, log=lambda m: None)
    assert pg_conn.execute("select count(*) from engagement").fetchone()[0] == 0
    assert pg_conn.execute("select count(*) from taste_points").fetchone()[0] == 0
    assert len(cards(pg_conn, DAY2)) == 10  # today's cards from the empty profile


def test_saved_articles_guide_fresh_picks_and_outlast_a_reset(pg, pg_conn):
    learn_and_pick(pg, DAY1, log=lambda m: None)
    day1 = cards(pg_conn, DAY1)
    topic = Counter(c[3] for c in day1 if c[2] != "explore").most_common()[-1][0]  # the day's least-shown topic
    kept = [c for c in day1 if c[3] == topic]
    for i, c in enumerate(kept):
        pg_conn.execute("insert into saves (reader_id, article_id, saved_at) values (%s, %s, %s)",
                        (READER, c[1], DAY1 + timedelta(hours=1, minutes=i)))
    pg_conn.execute("update readers set taste_reset_at = %s, use_seed = false", (DAY1 + timedelta(hours=2),))
    learn_and_pick(pg, DAY2, log=lambda m: None)
    assert pg_conn.execute("select count(*) from engagement").fetchone()[0] == 0  # the reset forgot the reading
    kinds = dict(pg_conn.execute("select kind, count(*) from taste_points group by kind").fetchall())
    assert kinds == {"saved": 1}  # but not what was kept
    day2 = cards(pg_conn, DAY2)
    fresh = [c for c in day2 if c[2] == "fresh"]
    assert fresh[0][3] == topic  # the best fresh card is like what was saved
    assert any(c[4].startswith(f"Close to “{topic} ") and c[4].endswith("which you saved") for c in fresh)


def test_the_old_ratings_seed_the_first_profile(pg, pg_conn):
    keys = ["databases0", "databases1", "energy0"]
    for key, rating in zip(keys, (5, 5, 1), strict=True):
        pg_conn.execute("insert into legacy_ratings (url_key, rating) values (%s, %s)", (key, rating))
    learn_and_pick(pg, DAY1, log=lambda m: None)
    arms = {(k, key): (a, b) for k, key, a, b in pg_conn.execute("select kind, key, alpha, beta from taste_arms").fetchall()}
    assert arms[("topic", "databases")][0] > 2.5 and arms[("topic", "energy")][1] > 1.4
    assert pg_conn.execute("select count(*) from taste_points where kind = 'focus'").fetchone()[0] == 0  # the seed is not "now"
