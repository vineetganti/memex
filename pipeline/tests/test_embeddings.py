"""The domain gate and the near-duplicate check (embeddings.py), on the stand-in embedder from conftest.py, plus one
check of the real model that runs only where it is already downloaded."""
from datetime import timedelta

import numpy as np
import pytest

from memex import embeddings
from memex.config import settings
from memex.daily import run_feed, url_key
from memex.db.store import Store
from memex.embeddings import DomainGate, TitleIndex, gate_text
from memex.schemas import Document
from tests.conftest import words_embed
from tests.test_daily import NOW, OLD, OLD2, A, B, archive_run, entry, fake_grade


def pool_article(store: Store, title: str, url: str = "https://x.dev/old") -> None:
    """An article already in the pool, saved without vectors, as the import from the old pipeline leaves it."""
    doc = Document(id="d", source_id="a", source_type="rss", title=title, url=url, body_text="")
    store.save_article(url_key="old", grade=fake_grade()(doc), published=None, unverified=[], state="admitted", reason=None,
                       via="legacy")


def index(*titles: str) -> TitleIndex:
    return TitleIndex([f"k{i}" for i in range(len(titles))], list(titles), words_embed(list(titles)))


def test_a_title_said_again_is_a_duplicate_unless_its_numbers_clash():
    pool = index("Postgres 17 released", "The first images from the new Roman Space Telescope are out",
                 "Making failure diagnosis reliable")
    check = lambda title, **kw: pool.duplicate_of(title, words_embed([title])[0], **kw)
    assert check("Making Failure Diagnosis Reliable!") == "k2"
    assert check("Postgres 18 released") is None  # both carry numbers and they differ
    assert check("Postgres 17 released") == "k0"
    assert check("The first images from the new Roman Space Telescope are out 2026") == "k1"  # numbers on one side only
    assert check("Making failure diagnosis reliable", own_key="k2") is None  # an updated page is not a copy of itself
    assert check("Something else entirely") is None


def test_titles_accepted_during_a_run_are_checked_too():
    pool = TitleIndex([], [], np.zeros((0, 384), np.float32))
    v = words_embed(["Inside the query planner"])[0]
    assert pool.duplicate_of("Inside the query planner", v) is None
    pool.add("new", "Inside the query planner", v)
    assert pool.duplicate_of("Inside the query planner", v) == "new"


def test_the_gate_keeps_the_domains_and_stops_what_is_outside_them(monkeypatch):
    monkeypatch.setattr(embeddings, "GATE_MARGIN", 0.0)
    gate = DomainGate(words_embed)
    inside, outside = gate.score(["Inside the Postgres query planner", "A recipe for dinner"])
    assert inside.topic == "databases" and inside.passes
    assert not outside.passes and outside.margin < 0


def test_gate_text_is_the_title_and_the_start_of_the_snippet_as_plain_text():
    assert gate_text(" Title ", "<p>Some <b>bold</b>\n text</p>") == "Title. Some bold text"
    assert gate_text("Title") == "Title"
    assert len(gate_text("T", "word " * 500)) <= len("T. ") + embeddings.SNIPPET_CHARS


def test_the_daily_run_drops_what_the_gate_stops_before_the_caps(tmp_path, monkeypatch):
    monkeypatch.setattr(embeddings, "GATE_MARGIN", 0.0)
    store = Store(tmp_path / "t.sqlite")
    feeds = {A.url: [entry("r1", days_old=0, body="", title="A recipe for dinner"),
                     entry("d1", days_old=1, title="Inside the Postgres query planner")],
             B.url: []}
    rep = run_feed(store=store, sources=[A, B], now=NOW, per_source_cap=1, fetch=lambda u: feeds[u], grade=fake_grade(),
                   log=lambda m: None)
    assert [f.item.title for f in rep.items] == ["Inside the Postgres query planner"]  # the newer recipe did not take the place
    assert rep.skipped["outside_domains"] == 1 and store.seen(url_key("https://x.dev/r1"))
    _, titles, vectors = store.title_index()
    assert titles == ["Inside the Postgres query planner"] and vectors.shape == (1, 384)


def test_old_articles_get_title_vectors_on_the_next_run(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    pool_article(store, "An old post")
    assert store.titles_without_vectors() == [("old", "An old post")]
    feeds = {A.url: [entry("n1", title="An old post")], B.url: []}  # the same title from another url
    rep = run_feed(store=store, sources=[A, B], now=NOW, fetch=lambda u: feeds[u], grade=fake_grade(), log=lambda m: None)
    assert store.titles_without_vectors() == [] and rep.skipped["near_duplicate"] == 1


def test_an_archive_post_the_pool_already_has_costs_no_try_and_the_next_blog_is_tried(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    pool_article(store, "Inside the Postgres query planner")
    feeds = {A.url: [], OLD.url: [entry("o1", 200, host="old.dev", title="Inside the Postgres query planner")],
             OLD2.url: [entry("q1", 100, host="old2.dev", title="Another old post")]}
    now = NOW if NOW.toordinal() % 2 == 0 else NOW + timedelta(days=1)  # the rotation starts at "old" on this day
    rep, _ = archive_run(tmp_path, feeds, now=now, store=store, archive_tries=1)
    assert rep.skipped["near_duplicate"] == 1 and rep.archive_picked == ["https://old2.dev/q1"]


@pytest.mark.skipif(not any(settings.model_cache.glob("models--*bge-small-en-v1.5*")), reason="the embedding model is not downloaded")
def test_the_real_model_gives_unit_vectors_and_tells_the_domains_apart():
    real = embeddings.FastEmbed()
    v = real(["Inside the Postgres query planner", "Making failure diagnosis reliable"])
    assert v.shape == (2, 384) and np.allclose(np.linalg.norm(v, axis=1), 1, atol=1e-3)
    gate = DomainGate(real)
    inside, outside = gate.score(["How we cut p99 latency in our Postgres connection pooler",
                                  "Ten easy pasta recipes for busy weeknights"])
    assert inside.margin > outside.margin + 0.1
