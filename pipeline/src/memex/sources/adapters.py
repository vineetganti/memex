"""Sources whose documents are not web pages, each read by a module of its own: NITI Aayog's division reports (PDFs,
sources/niti.py) and SEC EDGAR's new S-1 filings from energy and tech companies (sources/edgar.py). An adapter lists
entries like a feed, then builds the document for an entry itself, because the article fetcher reads only HTML pages.

The daily run reads these sources as kind "adapter" and does not apply its date window to them: a NITI report is dated
only by its month, and EDGAR's list holds new filings anyway. An entry is new until it has been handled once.

Called by: daily.py (open_adapter). Tests: tests/test_adapters.py, on made-up responses."""
from collections.abc import Callable
from typing import Protocol

import httpx

from memex.schemas import Document
from memex.sources import edgar, niti
from memex.sources.registry import Source
from memex.sources.rss import FeedEntry

EDGAR_FORM = "S-1"
EDGAR_COUNT = 40  # the newest filings of the form across all industries; a few a week are energy or tech

Client = Callable[[], httpx.Client]


class Adapter(Protocol):
    def entries(self) -> list[FeedEntry]: ...

    def document(self, entry: FeedEntry) -> tuple[Document | None, str]:
        """(document, reason). A reason in daily.TRANSIENT ('error') is tried again next run; any other is final."""
        ...


def niti_client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": niti.USER_AGENT}, timeout=60, follow_redirects=True)


class NitiReports:
    """The reports on NITI's listing page. A report's document is the text of its PDF (at most niti.MAX_PAGES pages);
    a scanned PDF with no text layer, or one over niti.MAX_PDF_BYTES, is skipped."""

    def __init__(self, make_client: Client = niti_client):
        self.make_client = make_client
        self.reports: dict[str, niti.Report] = {}

    def entries(self) -> list[FeedEntry]:
        with self.make_client() as client:
            self.reports = {r.url: r for r in niti.fetch_reports(client)}
        return [FeedEntry(r.title, r.url, r.published, "") for r in self.reports.values()]

    def document(self, entry: FeedEntry) -> tuple[Document | None, str]:
        with self.make_client() as client:
            return niti.report_to_document(self.reports[entry.link], client)


class EdgarFilings:
    """The newest S-1 filings, kept when the company's SIC code is in energy or tech (edgar.classify). A filing's
    document is the start of its main document. The SEC asks every client to declare a contact, so this reads nothing
    until SEC_CONTACT is set: edgar.new_client raises first."""

    def __init__(self, make_client: Client = edgar.new_client):
        self.make_client = make_client
        self.filings: dict[str, tuple[edgar.Filing, dict]] = {}

    def entries(self) -> list[FeedEntry]:
        out = []
        with self.make_client() as client:
            cache = edgar.load_cache()  # company -> SIC code, on disk: a company is looked up once
            for filing in edgar.new_filings(client, EDGAR_FORM, EDGAR_COUNT):
                company = edgar.lookup_company(client, filing.cik, cache)
                if edgar.classify(company.get("sic")) is None:
                    continue
                self.filings[filing.index_url] = (filing, company)
                out.append(FeedEntry(edgar.filing_title(filing, company), filing.index_url, filing.updated, ""))
        return out

    def document(self, entry: FeedEntry) -> tuple[Document | None, str]:
        filing, company = self.filings[entry.link]
        try:
            with self.make_client() as client:
                return edgar.filing_to_document(client, filing, company)
        except httpx.HTTPError:
            return None, "error"


ADAPTERS: dict[str, Callable[[], Adapter]] = {"niti": NitiReports, "edgar": EdgarFilings}


def open_adapter(src: Source) -> Adapter:
    if src.id not in ADAPTERS:
        raise ValueError(f"no adapter for {src.id!r}")
    return ADAPTERS[src.id]()
