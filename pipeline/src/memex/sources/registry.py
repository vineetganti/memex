"""Source registry: every place content comes from, and which public feed it belongs to.

This is the seed list for the shared pool: the daily run reads the usable rss, sitemap, page, hub and adapter sources.
Hubs (sources/hubs.py) are places where other readers already picked what is worth reading: Hacker News, Lobsters and
paper lists. Adapters (sources/adapters.py) read sources whose documents are not web pages: NITI's PDF reports and
EDGAR's filings. `section` splits a feed into labelled groups. Engineering sources come from engineering_feeds.json (verified by
scripts/probe_feeds.py). Email sources are records of the old newsletter setup and are never fetched; planned
sources are not built yet.
"""
import json
from dataclasses import dataclass
from pathlib import Path

# Display order matters: this is the order of sections on the site.
FEEDS: dict[str, str] = {
    "engineering": "Engineering and AI labs",
    "tech": "Tech",
    "markets": "Markets and economy",
    "regulation": "Policy and regulation",
    "world": "World",
    "science": "Science and research",
    "aerospace-defence": "Aerospace and defence",
    "hubs": "Hubs: Hacker News, Lobsters and papers",
    "discovered": "Discovered sites",  # found by sources/discover.py, kept in the sources table
}
READABLE = ("rss", "sitemap", "page", "hub", "adapter")  # the kinds the daily run reads; email and none are records only
ENGINEERING_SECTIONS: dict[str, str] = {
    "ai-lab": "AI labs and research",
    "bigtech": "Big tech engineering",
    "infra": "Infrastructure and developer platforms",
    "product": "Product and startup engineering",
    "india": "Indian scale engineering",
    "archive": "From the archive: older reads from the feeds",  # filled by daily.py, never by a source's own section
}


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    feed: str  # key of FEEDS
    kind: str  # rss | sitemap | page | hub | adapter | email | none
    url: str  # feed url, sender entry (email), or page url
    section: str = ""
    status: str = "planned"  # verified | candidate | no_feed | planned | parked
    active: bool = True
    full_text_in_feed: bool | None = None
    note: str = ""
    include: tuple[str, ...] = ()  # kind "sitemap" or "page": URL path prefixes worth reading; "{year}" means this and last year
    depth: int = 0  # kind "page": exact number of path segments of an article URL (0 = any); category pages sit at other depths
    cap: int = 0  # most new items one run takes from this source; 0 = the run's own per-source cap
    no_fetch: bool = False  # grade the text the source gives (a paper's abstract) and never fetch the page


def _engineering() -> list[Source]:
    data = json.loads((Path(__file__).with_name("engineering_feeds.json")).read_text(encoding="utf-8"))
    return [
        Source(id=d["id"], name=d["name"], feed="engineering", kind=d["kind"], url=d["url"], section=d["section"],
               status=d["status"], active=d.get("active", True), full_text_in_feed=d.get("full_text_in_feed"), note=d.get("note", ""),
               include=tuple(d.get("include", ())), depth=d.get("depth", 0))
        for d in data
    ]


EMAIL_AND_PLANNED: list[Source] = [
    # Email newsletters (match the sender allowlist)
    Source("tldr", "TLDR", "tech", "email", "@tldrnewsletter.com", status="verified"),
    Source("substack", "Substack newsletters", "tech", "email", "@substack.com", status="verified", note="Lenny's, The Sequence, Refactoring; also notification mail"),
    Source("medium-digest", "Medium daily digest", "tech", "email", "@medium.com", status="verified", note="member-only stories are dropped; free ones are mostly company engineering blogs, which are read directly instead"),
    Source("langfuse", "Langfuse updates", "tech", "email", "marc@updates.langfuse.com", status="verified"),
    Source("learn-practice-play", "Learn Practice Play", "tech", "email", "paul@learnpracticeplay.com", status="candidate"),
    Source("seekingalpha", "Seeking Alpha", "markets", "email", "@seekingalpha.com", status="verified"),
    Source("economic-times", "Economic Times", "markets", "email", "newsletter@economictimesnews.com", status="verified"),
    Source("finshots", "Finshots", "markets", "email", "morning@finshots.in", status="verified"),
    Source("nytimes", "New York Times", "world", "email", "@nytimes.com", status="verified"),
    Source("hindu-epaper", "The Hindu ePaper", "world", "email", "updates@epth.hindugroup.org.in", status="parked", note="email has no articles, only tracked links to a likely login-gated e-paper"),
    # Checked 2026-11-02 and NOT ingestible with plain requests (captcha or JavaScript-only); captchas are not bypassed
    Source("cppp", "CPPP tenders (eprocure.gov.in/cppp)", "regulation", "none", "https://eprocure.gov.in/cppp/", status="no_feed", note="JavaScript-only app shell, no data in the HTML"),
    Source("gem", "GeM tenders", "regulation", "none", "https://gem.gov.in/", status="no_feed", note="captcha; email alerts need an Aadhaar and PAN account (user's call)"),
    Source("google-patents", "Google Patents", "tech", "none", "https://patents.google.com/", status="no_feed", note="JavaScript shell, no data in the HTML, no official API known"),
    Source("ipindia", "India Patent Office public search", "tech", "none", "https://iprsearch.ipindia.gov.in/PublicSearch/", status="no_feed", note="captcha"),
]

# Markets and policy, probed 2026-12-08 with one request each (docs/sources.md lists the ones left out and why).
MARKETS_AND_POLICY: list[Source] = [
    Source("finshots-rss", "Finshots", "markets", "rss", "https://finshots.in/rss/", "india", "verified",
           note="daily explainer on Indian business and markets, full text; 15 in 30 days"),
    Source("zerodha-zconnect", "Zerodha Z-Connect", "markets", "rss", "https://zerodha.com/z-connect/feed", "india", "verified",
           note="a broker's blog on market structure and rules, full text; 4 in 30 days"),
    Source("livemint-markets", "Mint markets", "markets", "rss", "https://www.livemint.com/rss/markets", "india", "candidate",
           note="news, short summaries; paywalled articles are skipped"),
    Source("et-markets", "Economic Times markets", "markets", "rss", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
           "india", "candidate", note="high-volume news, short summaries"),
    Source("bs-markets", "Business Standard markets", "markets", "rss", "https://www.business-standard.com/rss/markets-106.rss", "india",
           "candidate", note="news, short summaries; many articles paywalled"),
    Source("fed-monetary", "Federal Reserve monetary policy", "markets", "rss", "https://www.federalreserve.gov/feeds/press_monetary.xml",
           "macro", "verified", note="FOMC statements and minutes; the all-press feed is mostly bank approvals"),
    Source("fed-feds-notes", "FEDS Notes (Federal Reserve)", "markets", "rss", "https://www.federalreserve.gov/feeds/feds_notes.xml", "macro",
           "verified", note="short research notes; 9 in 30 days"),
    Source("fed-speeches", "Federal Reserve speeches", "markets", "rss", "https://www.federalreserve.gov/feeds/speeches.xml", "macro",
           "candidate", note="12 in 30 days, titles only"),
    Source("liberty-street", "Liberty Street Economics (New York Fed)", "markets", "rss", "https://libertystreeteconomics.newyorkfed.org/feed/",
           "macro", "verified", note="research blog, full text; 7 in 30 days"),
    Source("ecb-blog", "ECB blog", "markets", "rss", "https://www.ecb.europa.eu/rss/blog.html", "macro", "verified",
           note="titles only, the page is fetched; 6 in 30 days"),
    Source("noahpinion", "Noahpinion", "markets", "rss", "https://www.noahpinion.blog/feed", "macro", "verified",
           note="economics commentary on Substack, full text; paywalled posts are skipped"),
    Source("eia-today", "EIA Today in Energy", "markets", "rss", "https://www.eia.gov/rss/todayinenergy.xml", "energy", "verified",
           note="short data-driven energy analyses; 13 in 30 days"),
    Source("carbon-brief", "Carbon Brief", "markets", "rss", "https://www.carbonbrief.org/feed", "energy", "verified",
           note="climate and energy analysis, full text; climate science alone is outside the domains"),
    Source("canary-media", "Canary Media", "markets", "rss", "https://www.canarymedia.com/rss.rss", "energy", "candidate",
           note="clean-energy news, summaries; 57 in 30 days"),
    Source("sebi", "SEBI", "regulation", "rss", "https://www.sebi.gov.in/sebirss.xml", "india", "candidate",
           include=("/legal/", "/media-and-notifications/press-releases/", "/reports-and-statistics/"),
           note="about 30 items a day, mostly recovery notices, orders and appeals: only circulars, regulations, press releases and reports are kept"),
    Source("rbi-notifications", "RBI notifications", "regulation", "rss", "https://www.rbi.org.in/notifications_rss.xml", "india", "parked",
           note="answered once, then 418 Unauthorised Access, as RBI's press release, speech and publication feeds and its robots.txt "
                "do: a firewall against automated readers; not evaded"),
    # Read by modules of their own (sources/adapters.py), since their documents are not web pages
    Source("niti", "NITI Aayog division reports", "regulation", "adapter", "https://www.niti.gov.in/publications/division-reports",
           "india", "verified", cap=2,
           note="sources/niti.py: the listing's PDFs, dated by month only, at most 80 pages read; built and run end to end 2026-11-02"),
    Source("edgar", "SEC EDGAR new S-1 filings (energy and tech)", "markets", "adapter",
           "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=S-1&company=&dateb=&owner=include&start=0&count=40&output=atom",
           "filings", "verified",
           note="sources/edgar.py: the newest 40 S-1s, kept when the company's SIC code is energy or tech; the start of the main "
                "document is graded. Reads nothing until SEC_CONTACT is set (the SEC wants a contact in every request)"),
    Source("medianama", "MediaNama", "regulation", "rss", "https://www.medianama.com/feed/", "tech-policy", "verified",
           note="Indian tech policy; some articles paywalled"),
    Source("eff", "EFF Deeplinks", "regulation", "rss", "https://www.eff.org/rss/updates.xml", "tech-policy", "verified",
           note="digital rights and tech policy, full text; 33 in 30 days"),
    Source("stratechery", "Stratechery", "tech", "rss", "https://stratechery.com/feed/", "strategy", "candidate",
           note="tech strategy; the free weekly articles (subscriber updates are paywalled)"),
]

# Science and research feeds, probed once each on 2026-11-03 (scripts/probe_feeds.py style; results in docs/sources.md).
# (id, name, topic, url, status, note). Topic is the section: litho | space | astronomy | psychology | quantum | ocw | arxiv
_SCIENCE: list[tuple[str, str, str, str, str, str]] = [
    ("nasa-news", "NASA news", "space", "https://www.nasa.gov/feed/", "verified", "10 entries, full text in feed"),
    ("esa-space-science", "ESA top news", "space", "https://www.esa.int/rssfeed/TopNews", "verified", "summaries; the Space_Science feed is gone (404 on 2026-12-08), TopNews is mostly space science"),
    ("spacenews", "SpaceNews", "space", "https://spacenews.com/feed/", "verified", "trade news, not a primary source; some items paywalled"),
    ("planetary-society", "The Planetary Society", "space", "https://www.planetary.org/rss/articles", "verified", "feed gives titles only (about 100 chars); fetch the page"),
    ("eso-press", "ESO press releases", "astronomy", "https://www.eso.org/public/news/feed/", "verified", "low volume (1 in 30 days)"),
    ("noirlab-news", "NOIRLab news", "astronomy", "https://noirlab.edu/public/news/feed/", "verified", "low volume"),
    ("esa-webb", "ESA/Webb news", "astronomy", "https://esawebb.org/news/feed/", "verified", "low volume"),
    ("nature-astronomy", "Nature Astronomy", "astronomy", "https://www.nature.com/natastron.rss", "verified", "RSS 1.0; abstracts only, most articles paywalled"),
    ("semiengineering", "Semiconductor Engineering", "litho", "https://semiengineering.com/feed/", "verified", "full text in feed; trade press covering EUV and lithography"),
    ("ieee-spectrum-semis", "IEEE Spectrum: semiconductors", "litho", "https://spectrum.ieee.org/feeds/topic/semiconductors.rss", "verified", "slow (5 in 30 days)"),
    ("eetimes", "EE Times", "litho", "https://www.eetimes.com/feed/", "verified", "titles and short summaries"),
    ("nature-nanotech", "Nature Nanotechnology", "litho", "https://www.nature.com/nnano.rss", "verified", "RSS 1.0; abstracts only, mostly paywalled"),
    ("nature-electronics", "Nature Electronics", "litho", "https://www.nature.com/natelectron.rss", "verified", "RSS 1.0; abstracts only, mostly paywalled"),
    ("nature-photonics", "Nature Photonics", "litho", "https://www.nature.com/nphoton.rss", "verified", "RSS 1.0; abstracts only, mostly paywalled"),
    ("nature-human-behaviour", "Nature Human Behaviour", "psychology", "https://www.nature.com/nathumbehav.rss", "verified", "RSS 1.0; abstracts only, mostly paywalled"),
    ("elife-neuroscience", "eLife neuroscience", "psychology", "https://elifesciences.org/rss/subject/neuroscience.xml", "verified", "open access; 28 in 30 days"),
    ("frontiers-psychology", "Frontiers in Psychology", "psychology", "https://www.frontiersin.org/journals/psychology/rss", "verified", "open access; high volume, quality varies; needed a parser fix for its lowercase date tag"),
    ("greater-good", "Greater Good Science Center", "psychology", "https://greatergood.berkeley.edu/rss/articles", "verified", "popular science from UC Berkeley, full text"),
    ("psyche", "Psyche", "psychology", "https://psyche.co/feed", "verified", "essays, not research"),
    ("quanta", "Quanta Magazine", "quantum", "https://www.quantamagazine.org/feed/", "verified", "physics and computer science journalism"),
    ("nature-npj-qi", "npj Quantum Information", "quantum", "https://www.nature.com/npjqi.rss", "verified", "RSS 1.0; open access journal"),
    ("nature-physics", "Nature Physics", "quantum", "https://www.nature.com/nphys.rss", "verified", "RSS 1.0; abstracts only, mostly paywalled"),
    ("google-quantum-ai", "Google Quantum AI blog", "quantum", "https://blog.google/innovation-and-ai/models-and-research/quantum-computing/rss/", "verified", "found 2026-11-06; the old quantumai.google guess was a 404"),
    ("space-com", "Space.com", "space", "https://www.space.com/feeds.xml", "verified", "general space news, 50 entries; popular press, not a primary source"),
    ("quantum-journal", "Quantum (journal)", "quantum", "https://quantum-journal.org/feed/", "verified", "open access, 30 entries"),
    ("quantum-frontiers", "Quantum Frontiers (Caltech IQIM)", "quantum", "https://quantumfrontiers.com/feed/", "verified", "researcher blog"),
    ("scott-aaronson", "Shtetl-Optimized (Scott Aaronson)", "quantum", "https://scottaaronson.blog/?feed=rss2", "verified", "researcher blog; opinionated"),
    ("aws-quantum", "AWS Quantum Technologies blog", "quantum", "https://aws.amazon.com/blogs/quantum-computing/feed/", "verified", "vendor blog; 2 in 30 days"),
    ("mit-news", "MIT News", "ocw", "https://news.mit.edu/rss/feed", "parked", "403 to the pipeline since 2026-12-08 (not evaded); stood in for OCW, which has no live feed"),
    ("arxiv-quant-ph", "arXiv quant-ph", "arxiv", "https://rss.arxiv.org/rss/quant-ph", "candidate", "arXiv feeds were EMPTY when probed (Tuesday 05:00 UTC, between announcements); not yet seen with items. Abstracts only; high volume needs a cap"),
    ("arxiv-astro-ph-im", "arXiv astro-ph.IM", "arxiv", "https://rss.arxiv.org/rss/astro-ph.IM", "candidate", "empty when probed (see arxiv-quant-ph)"),
    ("arxiv-astro-ph-ep", "arXiv astro-ph.EP", "arxiv", "https://rss.arxiv.org/rss/astro-ph.EP", "candidate", "empty when probed"),
    ("arxiv-physics-space-ph", "arXiv physics.space-ph", "arxiv", "https://rss.arxiv.org/rss/physics.space-ph", "candidate", "empty when probed"),
    ("arxiv-physics-optics", "arXiv physics.optics", "arxiv", "https://rss.arxiv.org/rss/physics.optics", "candidate", "empty when probed; closest category to lithography optics"),
    ("arxiv-cond-mat-mes-hall", "arXiv cond-mat.mes-hall", "arxiv", "https://rss.arxiv.org/rss/cond-mat.mes-hall", "candidate", "empty when probed"),
    ("arxiv-q-bio-nc", "arXiv q-bio.NC", "arxiv", "https://rss.arxiv.org/rss/q-bio.NC", "candidate", "empty when probed; arXiv has no psychology category, this is neuroscience and cognition"),
    ("arxiv-cs-hc", "arXiv cs.HC", "arxiv", "https://rss.arxiv.org/rss/cs.HC", "candidate", "empty when probed"),
    # No usable feed (probed 2026-11-03)
    ("jpl-news", "NASA JPL news", "space", "https://www.jpl.nasa.gov/feeds/news/", "no_feed", "HTTP 403 to automated requests; not evaded"),
    ("nasa-apod", "NASA Astronomy Picture of the Day", "astronomy", "https://apod.nasa.gov/apod.rss", "no_feed", "returned an HTML page, not a feed"),
    ("webb-stsci", "Webb telescope (STScI)", "astronomy", "https://webbtelescope.org/rss", "no_feed", "returned an HTML page, not a feed"),
    ("hubble-nasa", "Hubble (NASA)", "astronomy", "https://science.nasa.gov/mission/hubble/feed/", "no_feed", "returned an HTML page, not a feed"),
    ("asml-news", "ASML news", "litho", "https://www.asml.com/en/news/rss", "no_feed", "404 at the guessed address; real feed not found"),
    ("imec-news", "imec news", "litho", "https://www.imec-int.com/en/rss.xml", "no_feed", "404 at the guessed address; real feed not found"),
    ("spie-news", "SPIE newsroom", "litho", "https://spie.org/news/rss", "no_feed", "returned malformed HTML, not a feed"),
    ("apa-news", "APA press releases", "psychology", "https://www.apa.org/news/press/releases/feed", "no_feed", "returned an HTML page, not a feed"),
    ("mit-ocw", "MIT OpenCourseWare", "ocw", "https://ocw.mit.edu/", "no_feed", "old feed address 404s, the pheedo address no longer resolves, the site publishes no feed; courses are static, so a page or sitemap poll would be needed (unverified)"),
    ("microsoft-quantum", "Microsoft Azure Quantum blog", "quantum", "https://azure.microsoft.com/en-us/blog/quantum/feed/", "verified", "dormant: newest entry 2026-06-02"),
    ("qiskit-medium", "Qiskit blog (Medium)", "quantum", "https://medium.com/feed/qiskit", "verified", "dormant: newest entry 2024-01-25, the blog moved"),
]


# Science sources with no feed, read by polling the listing page (sources/pagepoll.py). Probed 2026-11-06.
SCIENCE_PAGES: list[Source] = [
    Source("ibm-quantum", "IBM Quantum blog", "science", "page", "https://www.ibm.com/quantum/blog", "quantum", "candidate",
           include=("/quantum/blog/",), depth=3, note="no feed; articles are /quantum/blog/<slug>"),
    Source("bps-digest", "BPS Research Digest", "science", "page", "https://www.bps.org.uk/research-digest", "psychology", "candidate",
           include=("/research-digest/",), depth=2, note="no feed; articles are /research-digest/<slug>"),
    Source("tsmc-news", "TSMC press room", "science", "page", "https://pr.tsmc.com/english/latest-news", "litho", "parked",
           include=("/english/news/",), depth=3, note="403 to the pipeline since 2026-12-08 (not evaded); no feed, articles are /english/news/<number>"),
]


def _science() -> list[Source]:
    # The arXiv rows are kept as the record of the owner's categories (ARXIV_CATEGORIES), but each one lists about 50 to
    # 100 papers a day: they are read through the arxiv hub instead, a few a day.
    return SCIENCE_PAGES + [Source(id=i, name=n, feed="science", kind="rss" if s != "no_feed" else "none", url=u, section=t, status=s,
                   active=i not in ("microsoft-quantum", "qiskit-medium") and t != "arxiv", note=note)
            for i, n, t, u, s, note in _SCIENCE]


ARXIV_CATEGORIES: tuple[str, ...] = tuple(u.rsplit("/", 1)[-1] for _, _, t, u, _, _ in _SCIENCE if t == "arxiv")


_AERO = "aerospace-defence"
# Probed 2026-11-03. RSS where one exists, otherwise the site's own sitemap (kind "sitemap") filtered to its news paths.
# Sitemap sources are "candidate" until a live run has proven their pages extract; lastmod is noisy on these sites
# (Saab: 501 job postings and Boeing: 222 template pages touched in 30 days), hence the include prefixes.
AEROSPACE_DEFENCE: list[Source] = [
    Source("breaking-defense", "Breaking Defense", _AERO, "rss", "https://breakingdefense.com/feed/", "news", "verified", note="15 entries, all dated"),
    Source("defensescoop", "DefenseScoop", _AERO, "rss", "https://defensescoop.com/feed/", "news", "verified"),
    Source("defense-news", "Defense News", _AERO, "rss", "https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml", "news", "verified"),
    Source("twz", "The War Zone", _AERO, "rss", "https://www.twz.com/feed", "news", "verified", note="29 entries"),
    Source("airandspaceforces", "Air & Space Forces Magazine", _AERO, "rss", "https://www.airandspaceforces.com/feed/", "news", "verified"),
    Source("flightglobal", "FlightGlobal", _AERO, "rss", "https://www.flightglobal.com/rss", "news", "verified", note="partly paywalled; the paywall rule skips those"),
    Source("nasa-aeronautics", "NASA aeronautics", _AERO, "rss", "https://www.nasa.gov/aeronautics/feed/", "research", "verified"),
    Source("airbus", "Airbus", _AERO, "rss", "https://www.airbus.com/en/rss.xml", "industry", "verified", note="low volume (1 in 30 days)"),
    Source("space-india", "Space India", _AERO, "rss", "https://space-india.com/feed/", "news", "verified", note="Indian space sector news; found 2026-11-06"),
    Source("bharat-shakti", "Bharat Shakti", _AERO, "rss", "https://bharatshakti.in/feed/", "news", "verified", note="Indian defence news; found 2026-11-06"),
    Source("lockheed", "Lockheed Martin news", _AERO, "sitemap", "https://www.lockheedmartin.com/sitemap-en-us.xml", "industry", "candidate",
           include=("/en-us/news/",), note="2,117 URLs, all with lastmod"),
    Source("boeing", "Boeing features", _AERO, "sitemap", "https://www.boeing.com/sitemap.xml", "industry", "candidate",
           include=("/features/{year}/",), note="lastmod looks bulk-touched (1,066 of 1,937 pages in 30 days): the text-hash gate matters here"),
    Source("rtx", "RTX news", _AERO, "sitemap", "https://www.rtx.com/sitemap.xml", "industry", "candidate", include=("/news/news-center/", "/news/{year}/")),
    Source("darpa", "DARPA news", _AERO, "sitemap", "https://www.darpa.mil/sitemap.xml", "research", "candidate",
           include=("/news/{year}/",), note="program pages (/research/programs, 175 touched in 30 days) are deliberately left out as too noisy"),
    Source("saab", "Saab newsroom", _AERO, "sitemap", "https://www.saab.com/sitemap.xml", "industry", "candidate", include=("/newsroom/",),
           note="10,901 URLs; English newsroom only (the /sv/ copies and 501 job postings are excluded)"),
    Source("anduril", "Anduril news", _AERO, "sitemap", "https://www.anduril.com/sitemap.xml", "industry", "candidate", include=("/news/",), active=False,
           note="inactive: the pages are a JavaScript app (one <p> in the HTML, extraction under 800 chars), unreadable without a headless browser, which is not built"),
    Source("northrop", "Northrop Grumman", _AERO, "sitemap", "https://www.northropgrumman.com/sitemap.xml", "industry", "candidate", active=False,
           note="sitemap exists (the first one listed is video-only); URL shapes not analysed yet, so inactive"),
    Source("aviation-week", "Aviation Week", _AERO, "rss", "https://aviationweek.com/rss.xml", "news", "verified", active=False,
           note="dormant: newest entry 2026-03-31, and mostly paywalled"),
    # Probed 2026-11-03, not usable
    Source("dod-releases", "US DoD releases", _AERO, "none", "https://www.defense.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=9&Site=945&max=10", "news", "no_feed",
           note="feed parses but has 0 entries; the site may have moved (war.gov)"),
    Source("sipri", "SIPRI", _AERO, "none", "https://www.sipri.org/", "research", "no_feed", note="RSS 404; the sitemap is an index of 58 children, too many hops"),
    Source("faa", "FAA newsroom", _AERO, "none", "https://www.faa.gov/newsroom", "industry", "no_feed", note="RSS 404; the sitemap is an index of 14 children"),
    Source("general-dynamics", "General Dynamics", _AERO, "none", "https://www.gd.com/", "industry", "no_feed", note="robots.txt and sitemap answer 403; not evaded"),
    Source("bae-systems", "BAE Systems", _AERO, "none", "https://www.baesystems.com/", "industry", "no_feed", note="sitemap answers 403; not evaded"),
    Source("drdo", "DRDO", _AERO, "none", "https://www.drdo.gov.in/", "research", "no_feed", note="connection timed out from here"),
    Source("isro", "ISRO", _AERO, "none", "https://www.isro.gov.in/", "research", "no_feed", note="no robots.txt or sitemap (404); needs a listing-page poll"),
    Source("hal", "Hindustan Aeronautics", _AERO, "none", "https://hal-india.co.in/", "industry", "no_feed", note="sitemap lists a single URL"),
]

# Checked 2026-12-08 with one live call each (sources/hubs.py has the rules). cap: the most new items one run takes;
# no_fetch: graded on the abstract the hub gives.
HUBS: list[Source] = [
    Source("hn", "Hacker News", "hubs", "hub", "https://hn.algolia.com/api/v1/search_by_date", status="verified", cap=15,
           note="stories from the last 48 hours with at least 100 points, about 40 a day, most points first"),
    Source("lobsters", "Lobsters", "hubs", "hub", "https://lobste.rs/hottest.json", status="verified", cap=10,
           note="the 25 hottest stories, with their tags"),
    Source("hf-papers", "Hugging Face daily papers", "hubs", "hub", "https://huggingface.co/api/daily_papers", status="verified",
           cap=8, no_fetch=True, note="AI papers with at least 10 upvotes (of about 50 a day), most upvotes first"),
    Source("arxiv", "arXiv", "hubs", "hub", "https://export.arxiv.org/api/query", status="verified", cap=7, no_fetch=True,
           note="the newest papers in ARXIV_CATEGORIES, two per category, from one API call"),
]

SOURCES: list[Source] = _engineering() + EMAIL_AND_PLANNED + MARKETS_AND_POLICY + _science() + AEROSPACE_DEFENCE + HUBS


def by_feed(feed: str, *, usable_only: bool = False) -> list[Source]:
    out = [s for s in SOURCES if s.feed == feed]
    return [s for s in out if s.status in ("verified", "candidate") and s.active] if usable_only else out
