"""Calibrates the domain gate and the near-duplicate check (embeddings.py) on real headlines.

  python -I evals/domain_gate.py collect   # recent stories: Hacker News (>=100 points), Lobsters, arXiv, the seed feeds
  python -I evals/domain_gate.py label     # Claude (the grading model) names each one's domain from its title and snippet
  python -I evals/domain_gate.py report    # how many in-domain stories the gate keeps and off-domain ones it stops
  python -I evals/domain_gate.py pairs     # the most alike titles, to check the near-duplicate threshold

The labels are the target: the gate should stop only what the grader would call "none" from the same title and snippet,
and keep everything it is unsure about. Data goes to data/domain-gate/ (git-ignored); results are in evals/README.md."""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import numpy as np

from memex.config import ROOT
from memex.embeddings import DomainGate, FastEmbed, gate_text, numbers, plain
from memex.sources.registry import SOURCES
from memex.sources.rss import fetch_entries, parse_feed
from memex.summarize.backend import ClaudeCliBackend
from memex.summarize.prompts import UNTRUSTED_NOTICE, _domain_lines
from memex.taxonomy import DOMAIN_KEYS, TOPIC_KEYS

DATA = ROOT / "data" / "domain-gate"
ITEMS, LABELS = DATA / "items.jsonl", DATA / "labels.jsonl"
AGENT = {"User-Agent": "memex/0.1 (personal feed reader)"}
ARXIV_CATEGORIES = ("cs.AI", "cs.CL", "cs.LG", "cs.DC", "cs.DB", "cs.CR", "quant-ph", "astro-ph.IM", "astro-ph.EP",
                    "physics.space-ph", "physics.optics", "cond-mat.mes-hall", "q-bio.NC", "cs.HC")
RECALL_TARGET = 0.97  # share of in-domain stories the gate must keep


def _hn(client: httpx.Client, days: int) -> list[dict]:
    since = int((datetime.now(UTC) - timedelta(days=days)).timestamp())
    r = client.get("https://hn.algolia.com/api/v1/search_by_date",
                   params={"tags": "story", "numericFilters": f"created_at_i>{since},points>=100", "hitsPerPage": 1000})
    r.raise_for_status()
    return [{"via": "hn", "title": h["title"], "snippet": plain(h.get("story_text") or ""),
             "url": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"}
            for h in r.json()["hits"] if h.get("title")]


def _lobsters(client: httpx.Client) -> list[dict]:
    out, ids = [], set()
    for listing in ("hottest", "newest"):
        for page in (1, 2, 3):
            r = client.get(f"https://lobste.rs/{listing}.json", params={"page": page})
            r.raise_for_status()
            for s in r.json():
                if s["short_id"] in ids:
                    continue
                ids.add(s["short_id"])
                snippet = " ".join(filter(None, [plain(s.get("description") or ""), "Tags: " + ", ".join(s.get("tags", []))]))
                out.append({"via": "lobsters", "title": s["title"], "snippet": snippet, "url": s.get("url") or s["short_id_url"]})
            time.sleep(1)
    return out


def _arxiv(client: httpx.Client, per_category: int) -> list[dict]:
    out = []
    for cat in ARXIV_CATEGORIES:
        r = client.get("https://export.arxiv.org/api/query", params={
            "search_query": f"cat:{cat}", "sortBy": "submittedDate", "sortOrder": "descending", "max_results": per_category})
        r.raise_for_status()
        out += [{"via": f"arxiv:{cat}", "title": " ".join(e.title.split()), "snippet": plain(e.body_html), "url": e.link}
                for e in parse_feed(r.content)[1]]
        time.sleep(3)  # arXiv asks for one request every three seconds
    return out


def _seed(days: int, per_source: int) -> list[dict]:
    cutoff = datetime.now(UTC) - timedelta(days=days)
    sources = [s for s in SOURCES if s.kind == "rss" and s.status in ("verified", "candidate") and s.active
               and "arxiv.org" not in s.url]

    def one(src):
        try:
            entries = fetch_entries(src.url)
        except Exception as ex:  # noqa: BLE001 -- any failure of one feed only drops it from the sample
            return src, [], f"{type(ex).__name__}"
        recent = sorted((e for e in entries if e.link and e.title and (e.date is None or e.date >= cutoff)),
                        key=lambda e: e.date or cutoff, reverse=True)[:per_source]
        return src, recent, None

    out, failed = [], 0
    with ThreadPoolExecutor(8) as pool:
        for src, entries, error in pool.map(one, sources):
            failed += error is not None
            out += [{"via": f"seed:{src.id}", "title": e.title, "snippet": plain(e.body_html)[:1000], "url": e.link} for e in entries]
    print(f"seed feeds: {len(sources)} read, {failed} failed")
    return out


def collect(args) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers=AGENT, timeout=30, follow_redirects=True) as client:
        items = _hn(client, args.days)
        print(f"hn: {len(items)}")
        lob = _lobsters(client)
        print(f"lobsters: {len(lob)}")
        arx = _arxiv(client, args.arxiv)
        print(f"arxiv: {len(arx)}")
    items += lob + arx + _seed(60, 4)
    seen, unique = set(), []
    for it in items:
        if it["url"] not in seen:
            seen.add(it["url"])
            unique.append(it)
    with ITEMS.open("w", encoding="utf-8") as f:
        for i, it in enumerate(unique):
            f.write(json.dumps({"id": i, **it}, ensure_ascii=False) + "\n")
    print(f"{len(unique)} items -> {ITEMS.relative_to(ROOT)}")


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


LABEL_SYSTEM = f"""You sort headlines for a reading app by subject.
{UNTRUSTED_NOTICE}

For each numbered item (a title, its site and sometimes a snippet), name the topic it is mainly about and that topic's domain:
{_domain_lines()}
A domain covers only its listed topics: an item that fits none of the topics is none, even when it is about science, business or
politics in general (an earthquake, a medical study or an election is none). When an item fits two domains, choose by its main
subject: building, training, serving or speeding up ML models (including GPUs and inference performance) is ai; general software
infrastructure that merely uses AI is systems.
Judge only from what is shown. When you cannot tell whether an item fits a topic, choose the topic: a later step reads the whole
article. Return one label per item, using its number; topic is null when the domain is none."""
LABEL_SCHEMA = {"type": "object", "properties": {"labels": {"type": "array", "items": {
    "type": "object", "properties": {"id": {"type": "integer"}, "domain": {"type": "string", "enum": list(DOMAIN_KEYS)},
                                     "topic": {"anyOf": [{"type": "string", "enum": list(TOPIC_KEYS)}, {"type": "null"}]}},
    "required": ["id", "domain", "topic"], "additionalProperties": False}}}, "required": ["labels"], "additionalProperties": False}


def label(args) -> None:
    items, done = load(ITEMS), {l["id"] for l in load(LABELS)}
    todo = [it for it in items if it["id"] not in done]
    backend = ClaudeCliBackend(log_usage=False, timeout_s=300)
    for start in range(0, len(todo), args.batch):
        batch = todo[start:start + args.batch]
        prompt = "\n".join(f"{it['id']}. [{urlsplit(it['url']).netloc}] {it['title']}"
                           + (f" -- {it['snippet'][:200]}" if it["snippet"] else "") for it in batch)
        result = backend.run(system=LABEL_SYSTEM, prompt=prompt, schema=LABEL_SCHEMA, model=args.model, effort="low")
        wanted = {it["id"] for it in batch}
        # report() counts any domain but none as in a domain; the topic is kept to read the labels by
        got = [l for l in result.data["labels"] if l["id"] in wanted]
        with LABELS.open("a", encoding="utf-8") as f:
            for l in got:
                f.write(json.dumps(l) + "\n")
        print(f"labelled {start + len(batch)}/{len(todo)} ({len(wanted) - len({l['id'] for l in got})} missing in this batch)")


def _scored(embed) -> tuple[list[dict], list]:
    items, labels = load(ITEMS), {l["id"]: l["domain"] for l in load(LABELS)}
    items = [dict(it, domain=labels[it["id"]]) for it in items if it["id"] in labels]
    gate = DomainGate(embed)
    return items, gate.score([gate_text(it["title"], it["snippet"]) for it in items])


def report(args) -> None:
    items, scores = _scored(FastEmbed())
    on = np.array([it["domain"] != "none" for it in items])
    margin, closest = np.array([s.margin for s in scores]), np.array([s.closest for s in scores])
    print(f"{len(items)} labelled: {on.sum()} in a domain, {(~on).sum()} none")
    for name, values in (("margin", margin), ("closest", closest)):
        ranks = values.argsort().argsort()  # AUC from ranks (Mann-Whitney)
        auc = (ranks[on].sum() - on.sum() * (on.sum() - 1) / 2) / (on.sum() * (~on).sum())
        print(f"\n{name}: AUC {auc:.3f}")
        for target in (0.95, RECALL_TARGET, 0.99):
            t = np.quantile(values[on], 1 - target)
            print(f"  keep {target:.0%} of in-domain: threshold {t:+.3f}, stops {(values[~on] < t).mean():.0%} of none")
    t = np.quantile(margin[on], 1 - RECALL_TARGET)
    print(f"\nwith margin >= {t:+.3f}, by where the stories come from:")
    for via in sorted({it["via"].split(":")[0] for it in items}):
        idx = np.array([it["via"].split(":")[0] == via for it in items])
        stopped = margin < t
        print(f"  {via:9} {idx.sum():4} stories, {(on & idx).sum():4} in a domain: stops {(stopped & on & idx).sum():3} of those"
              f" and {(stopped & ~on & idx).sum():3} of {(~on & idx).sum():3} none")
    if args.show:
        order = margin.argsort()
        print("\nin a domain but stopped:")
        for i in order:
            if on[i] and margin[i] < t:
                print(f"  {margin[i]:+.3f} {items[i]['domain']:9} {items[i]['title'][:90]}")
        print("\nnone but kept (closest by margin):")
        for i in order[::-1]:
            if not on[i] and margin[i] >= t:
                print(f"  {margin[i]:+.3f} {scores[i].topic:22} {items[i]['title'][:90]}")


def pairs(args) -> None:
    items = load(ITEMS)
    titles = [it["title"] for it in items]
    v = FastEmbed()(titles)
    sims = v @ v.T
    np.fill_diagonal(sims, 0)
    i, j = np.triu_indices(len(items), 1)
    order = np.argsort(-sims[i, j])[:args.top]
    for k in order:
        a, b = i[k], j[k]
        same = numbers(titles[a]) == numbers(titles[b])
        print(f"{sims[a, b]:.3f} {'same numbers' if same else 'numbers differ':14} | {titles[a][:60]} | {titles[b][:60]}")


def main() -> None:
    sys.stdout.reconfigure(errors="replace")  # headlines carry characters a Windows console cannot show
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--days", type=int, default=10)
    c.add_argument("--arxiv", type=int, default=15, help="papers per arXiv category")
    l = sub.add_parser("label")
    l.add_argument("--batch", type=int, default=60)
    l.add_argument("--model", default="claude-haiku-5-5")
    r = sub.add_parser("report")
    r.add_argument("--show", action="store_true", help="list the stories the gate gets wrong")
    pr = sub.add_parser("pairs")
    pr.add_argument("--top", type=int, default=40)
    args = p.parse_args()
    {"collect": collect, "label": label, "report": report, "pairs": pairs}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
