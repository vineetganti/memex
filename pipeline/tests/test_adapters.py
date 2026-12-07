"""The adapter sources (sources/adapters.py) on made-up responses, and how the daily run reads them: no date window, the
adapter's own document in place of a page fetch, and skips that are final or tried again by their reason."""
from collections import Counter
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from memex.daily import run_feed
from memex.db.store import Store
from memex.schemas import Document
from memex.sources import adapters, edgar, niti
from memex.sources.registry import Source, by_feed
from memex.sources.rss import FeedEntry
from tests.test_daily import fake_grade
from tests.test_sources_new import FEED, INDEX

NOW = datetime(2026, 12, 8, tzinfo=UTC)
TEXT = "Grid batteries cut curtailment by 30 percent in the pilot states. " * 40


def mock(handler) -> adapters.Client:
    """A fresh client for each call, as the adapters close theirs after use."""
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


def test_niti_lists_the_reports_and_reads_a_reports_pdf(monkeypatch):
    listing = '<a href="/sites/default/files/2026-10/Grid-Storage.pdf" title="Battery storage for the grid"></a>'
    monkeypatch.setattr(niti, "pdf_to_text", lambda data, max_pages=80: (TEXT, 30, False))
    reports = adapters.NitiReports(mock(lambda r: httpx.Response(200, content=b"%PDF-1.4 fake") if r.url.path.endswith(".pdf")
                                        else httpx.Response(200, text=listing)))
    [entry] = reports.entries()
    assert entry.title == "Battery storage for the grid" and entry.date == datetime(2026, 10, 1, tzinfo=UTC)
    doc, why = reports.document(entry)
    assert doc.source_id == "niti" and doc.url == entry.link and doc.body_text == TEXT and why == "ok (30 pages)"


def edgar_routes(index_status: int = 200):
    main = f"<html><body><p>{TEXT}</p></body></html>"
    feed = FEED.replace(b"</feed>", b"""<entry><title>S-1 - Cure Bio Inc. (0000000042) (Filer)</title>
<link href="https://www.sec.gov/Archives/edgar/data/42/000004226000001/0000000042-26-000001-index.htm"/></entry></feed>""")
    companies = {"/submissions/CIK0001838987.json": {"name": "SunPower Inc.", "sic": "3674", "sicDescription": "Semiconductors & Related Devices"},
                 "/submissions/CIK0000000042.json": {"name": "Cure Bio Inc.", "sic": "2834", "sicDescription": "Pharmaceutical Preparations"}}
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        path = request.url.path
        if path.startswith("/submissions/"):
            return httpx.Response(200, json=companies[path])
        if path.endswith("-index.htm"):
            return httpx.Response(index_status, text=INDEX)
        if path.endswith("main-s1.htm"):
            return httpx.Response(200, text=main)
        return httpx.Response(200, content=feed)
    return handler, seen


def test_edgar_keeps_energy_and_tech_filings_and_reads_the_main_document(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "PAUSE_S", 0)
    monkeypatch.setattr(edgar, "CACHE", tmp_path / "companies.json")
    handler, seen = edgar_routes()
    filings = adapters.EdgarFilings(mock(handler))
    [entry] = filings.entries()  # the drug maker's filing is outside energy and tech
    assert entry.title == "S-1: SunPower Inc. (Semiconductors & Related Devices)"
    assert entry.link.endswith("0001838987-26-000012-index.htm")
    doc, why = filings.document(entry)
    assert doc.title == entry.title and doc.url.endswith("/main-s1.htm") and why.startswith("ok")
    assert sum(p.startswith("/submissions/") for p in seen) == 2
    filings.entries()  # SIC codes come from the cache after the first lookup
    assert sum(p.startswith("/submissions/") for p in seen) == 2


def test_an_edgar_server_error_is_tried_again_next_run(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "PAUSE_S", 0)
    monkeypatch.setattr(edgar, "CACHE", tmp_path / "companies.json")
    handler, _ = edgar_routes(index_status=503)
    filings = adapters.EdgarFilings(mock(handler))
    [entry] = filings.entries()
    assert filings.document(entry) == (None, "error")


def test_edgar_sends_nothing_without_a_declared_contact(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "settings", SimpleNamespace(sec_contact=""))
    src = Source("edgar", "EDGAR", "markets", "adapter", "https://www.sec.gov/")
    rep = run_feed(store=Store(tmp_path / "t.sqlite"), sources=[src], now=NOW, grade=fake_grade(), log=lambda m: None)
    assert rep.sources_ok == 0 and rep.feed_errors[0][0] == "edgar" and "SEC_CONTACT" in rep.feed_errors[0][1]


class FakeAdapter:
    def __init__(self, results: dict[str, tuple[str, tuple[Document | None, str]]]):
        """results: link -> (title, what document() returns)."""
        self.results = results
        self.asked: list[str] = []

    def entries(self) -> list[FeedEntry]:
        return [FeedEntry(title, link, datetime(2026, 9, 1, tzinfo=UTC), "") for link, (title, _) in self.results.items()]

    def document(self, entry: FeedEntry) -> tuple[Document | None, str]:
        self.asked.append(entry.link)
        return self.results[entry.link][1]


def test_the_daily_run_reads_an_adapter_without_a_date_window(tmp_path):
    src = Source("niti", "NITI", "regulation", "adapter", "https://niti.example/", cap=5)
    good = Document(id="niti:1", source_id="niti", source_type="page", title="Battery storage for the grid",
                    url="https://niti.example/a.pdf", published=datetime(2026, 9, 1, tzinfo=UTC), body_text=TEXT)
    fake = FakeAdapter({"https://niti.example/a.pdf": ("Battery storage for the grid", (good, "ok (12 pages)")),
                        "https://niti.example/b.pdf": ("Scanned annual review", (None, "no_text_layer")),
                        "https://niti.example/c.pdf": ("Transmission corridors", (None, "error"))})
    store = Store(tmp_path / "t.sqlite")

    def run():
        return run_feed(store=store, sources=[src], now=NOW, open_adapter=lambda s: fake, grade=fake_grade(),
                        ensure=lambda d: pytest.fail("an adapter's document is never fetched as a page"), log=lambda m: None)
    rep = run()  # the reports are three months old by their dates, and still new
    assert [f.item.title for f in rep.items] == ["Battery storage for the grid"] and rep.entries_in_window == 3
    assert rep.skipped == Counter({"no_text_layer": 1, "error": 1}) and store.articles()[0]["via"] == "seed"
    fake.asked.clear()
    again = run()  # a scanned PDF is a final skip; a server error is tried again
    assert fake.asked == ["https://niti.example/c.pdf"] and again.already_seen == 2


def test_the_registry_reads_niti_and_edgar_through_adapters_and_parks_rbi():
    regulation = {s.id: s for s in by_feed("regulation", usable_only=True)}
    assert regulation["niti"].kind == "adapter" and "rbi-notifications" not in regulation
    assert [s.id for s in by_feed("markets", usable_only=True) if s.kind == "adapter"] == ["edgar"]
    assert set(adapters.ADAPTERS) == {s.id for f in ("markets", "regulation") for s in by_feed(f) if s.kind == "adapter"}
    with pytest.raises(ValueError, match="no adapter"):
        adapters.open_adapter(Source("x", "X", "markets", "adapter", "https://x.dev/"))
