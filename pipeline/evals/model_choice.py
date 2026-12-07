"""Model test: which Claude model should grade the pool?

Grades the owner's rated articles with two models through `claude -p` (the subscription), on the production path
(summarize/grade.py: the same prompt, schema, effort and topic filter as the daily job), then reports how well each
model's quality score agrees with the owner's old ratings (skip = 1, good = 3, top learning = 5).

Decision rule, fixed before the first run on 2026-12-07: use the first model (the cheaper one) if its AUC is within 0.05
of the second's AND its share of summaries with unverified numbers is at most 5 points worse; otherwise use the second.
Results and how to read them: evals/README.md.

Called by: a person, by hand, from pipeline/. The article texts, grades and ratings are private: they stay in the
git-ignored data/model-choice/ folder and never enter the repository.
  python -I evals/model_choice.py fetch --db OLD_DB      re-fetch the rated articles (OLD_DB: the old pipeline's SQLite with ratings)
  python -I evals/model_choice.py grade [--models haiku,sonnet] [--limit N]
  python -I evals/model_choice.py report [--models haiku,sonnet]
"""
import argparse
import json
import random
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from memex.config import ROOT
from memex.schemas import Document, GradeOut
from memex.sources.article import USER_AGENT, fetch_article
from memex.summarize.backend import ClaudeCliBackend, LLMBackend, LLMError, LLMResult
from memex.summarize.checks import unverified_numbers
from memex.summarize.grade import admit, grade_article

DEFAULT_DATA = ROOT / "data" / "model-choice"
AUC_MARGIN = 0.05  # the cheaper model may be at most this much worse on AUC
UNVERIFIED_MARGIN = 0.05  # and at most 5 points worse on summaries with unverified numbers


class RecordingBackend:
    """Passes each call to the real backend and keeps the last result, so the report can show tokens and seconds."""

    def __init__(self, inner: LLMBackend) -> None:
        self.inner = inner
        self.last: LLMResult | None = None

    def run(self, **kwargs) -> LLMResult:
        self.last = self.inner.run(**kwargs)
        return self.last


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def _articles(data: Path) -> list[dict]:
    return json.loads((data / "articles.json").read_text(encoding="utf-8"))


# ---- data ----------------------------------------------------------------------------------------------------------
def rated_items(db: Path) -> list[dict]:
    """The owner's ratings from the old pipeline's database (tables labels and items), oldest first, one per article."""
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT l.url_key, l.rating, i.title, i.url, i.source_id, i.relevance, i.category FROM labels l "
        "JOIN items i ON i.url_key = l.url_key WHERE l.rating > 0 ORDER BY l.labeled_at").fetchall()
    con.close()
    seen, out = set(), []
    for key, rating, title, url, source_id, relevance, category in rows:
        if key in seen:
            continue
        seen.add(key)
        out.append({"url_key": key, "rating": rating, "title": title, "url": url, "source_id": source_id,
                    "old_relevance": relevance, "old_category": category})
    return out


def cmd_fetch(db: Path, data: Path) -> None:
    items = rated_items(db)
    out_path = data / "articles.json"
    done = {a["url_key"]: a for a in _articles(data)} if out_path.exists() else {}
    last_hit: dict[str, float] = {}
    robots: dict = {}
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=25, follow_redirects=True) as client:
        for n, it in enumerate(items, 1):
            if it["url_key"] in done and done[it["url_key"]].get("text"):
                continue
            host = urlsplit(it["url"]).netloc
            wait = 1.5 - (time.time() - last_hit.get(host, 0))
            if wait > 0:
                time.sleep(wait)  # polite: at most one request per host every 1.5 s
            got = fetch_article(it["url"], client, robots)
            last_hit[host] = time.time()
            rec = it | {"fetch": got.reason, "text": got.text or "", "words": len((got.text or "").split())}
            done[it["url_key"]] = rec
            print(f"[{n}/{len(items)}] {got.reason:10} {rec['words']:6} words  rating {it['rating']}")
            out_path.write_text(json.dumps(list(done.values()), ensure_ascii=False), encoding="utf-8")
    ok = [a for a in done.values() if a.get("text")]
    print(f"fetched text for {len(ok)} of {len(items)} rated articles")


def cmd_grade(data: Path, models: list[str], limit: int | None) -> None:
    articles = [a for a in _articles(data) if a.get("text")]
    if limit:
        articles = articles[:limit]
    backend = RecordingBackend(ClaudeCliBackend(log_usage=False, timeout_s=240))
    fields = set(GradeOut.model_fields)  # keep only what the model returned; titles and urls stay in articles.json
    for model in models:
        path = data / f"grades-{model}.jsonl"
        graded = {r["url_key"] for r in _rows(path) if r.get("ok")}
        todo = [a for a in articles if a["url_key"] not in graded]
        print(f"{model}: {len(todo)} to grade ({len(graded)} already done)")
        for n, a in enumerate(todo, 1):
            t0 = time.time()
            rec = {"url_key": a["url_key"], "model": model}
            doc = Document(id=f"eval:{a['url_key']}", source_id=a["source_id"] or "eval", source_type="page",
                           title=a["title"], url=a["url"], body_text=a["text"])
            try:
                grade = grade_article(doc, backend=backend, model=model)
                res = backend.last
                rec |= {"ok": True, "data": grade.model_dump(include=fields), "usage": res.usage,
                        "duration_ms": res.duration_ms, "cost_usd": res.cost_usd}
            except (LLMError, ValidationError) as ex:
                rec |= {"ok": False, "error": f"{type(ex).__name__}: {str(ex)[:300]}"}
            rec["wall_s"] = round(time.time() - t0, 1)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            q = rec["data"]["quality"] if rec.get("ok") else "ERR"
            print(f"  [{n}/{len(todo)}] {model:7} q={q} rating={a['rating']} {rec['wall_s']}s")


# ---- report ----------------------------------------------------------------------------------------------------------
def auc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def _ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    vx = sum((a - mx) ** 2 for a in rx) ** 0.5
    vy = sum((b - my) ** 2 for b in ry) ** 0.5
    return cov / (vx * vy) if vx and vy else None


def _fmt(x: float | None, nd: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{nd}f}"


def admitted(d: dict) -> bool:
    """The production admission rule (summarize/grade.py)."""
    return admit(GradeOut.model_validate(d)) is None


def boot_auc_diff(keys: list[str], ga: dict, gb: dict, articles: dict, n: int = 2000, seed: int = 7) -> tuple[float, float] | None:
    """Paired bootstrap over articles: a 95% interval for AUC(a) - AUC(b), good+top vs skip."""
    rng = random.Random(seed)
    diffs = []
    for _ in range(n):
        sample = [rng.choice(keys) for _ in keys]
        vals = [auc([g[k]["data"]["quality"] for k in sample if articles[k]["rating"] >= 3],
                    [g[k]["data"]["quality"] for k in sample if articles[k]["rating"] <= 1]) for g in (ga, gb)]
        if None not in vals:
            diffs.append(vals[0] - vals[1])
    if not diffs:
        return None
    diffs.sort()
    return diffs[int(0.025 * (len(diffs) - 1))], diffs[int(0.975 * (len(diffs) - 1))]


def cmd_report(data: Path, models: list[str]) -> None:
    articles = {a["url_key"]: a for a in _articles(data)}
    with_text = [a for a in articles.values() if a.get("text")]
    grades: dict[str, dict[str, dict]] = {}
    errors: dict[str, dict[str, dict]] = {}
    for model in models:
        rows = _rows(data / f"grades-{model}.jsonl")
        grades[model] = {r["url_key"]: r for r in rows if r.get("ok")}  # a later success wins over an earlier error
        errors[model] = {r["url_key"]: r for r in rows if not r.get("ok") and r["url_key"] not in grades[model]}
    common = [k for k in articles if all(k in grades[m] for m in models)]
    lines = [f"# Model test: {' vs '.join(models)} on the owner's rated articles", "",
             f"Rated articles: {len(articles)}; with fetched text: {len(with_text)}; graded by every model: {len(common)}.",
             "Positives = good or top learning (rating 3 or 5); negatives = skip (rating 1). Metrics use the articles every model graded.", "",
             "| Model | Graded | Errors | AUC good+top vs skip | AUC top vs rest | Spearman vs rating | Mean quality (skip / good / top) "
             "| Summaries with unverified numbers | Promotional | Mean input / output tokens | Mean seconds |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    summary: dict[str, dict] = {}
    for model in models:
        g = grades[model]
        rows = [(articles[k], g[k]) for k in common]

        def q(r: tuple[dict, dict]) -> int:
            return r[1]["data"]["quality"]

        means = []
        for lo, hi in ((0, 1), (2, 4), (5, 5)):
            grp = [q(r) for r in rows if lo <= r[0]["rating"] <= hi]
            means.append(_fmt(sum(grp) / len(grp), 1) if grp else "n/a")
        unver = [bool(unverified_numbers(r[0]["text"], r[1]["data"]["summary_2_lines"] + " " + r[1]["data"]["why_it_matters"])) for r in rows]
        promo = [r[1]["data"]["is_promotional"] for r in rows]
        # the CLI reports most of the prompt as cache reads or cache writes; all three are input
        ins = [sum((r[1].get("usage") or {}).get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
               for r in rows]
        outs = [(r[1].get("usage") or {}).get("output_tokens") or 0 for r in rows]
        secs = [r[1].get("wall_s") or 0 for r in rows]
        s = {"auc": auc([q(r) for r in rows if r[0]["rating"] >= 3], [q(r) for r in rows if r[0]["rating"] <= 1]),
             "auc_top": auc([q(r) for r in rows if r[0]["rating"] >= 5], [q(r) for r in rows if r[0]["rating"] < 5]),
             "rho": spearman([q(r) for r in rows], [r[0]["rating"] for r in rows]),
             "unverified": sum(unver) / len(unver) if unver else None}
        summary[model] = s
        n = len(rows) or 1
        lines.append(f"| {model} | {len(g)} | {len(errors[model])} | {_fmt(s['auc'])} | {_fmt(s['auc_top'])} | {_fmt(s['rho'])} "
                     f"| {' / '.join(means)} | {_fmt(s['unverified'] and s['unverified'] * 100, 0)}% | {sum(promo) / n * 100:.0f}% "
                     f"| {sum(ins) / n:.0f} / {sum(outs) / n:.0f} | {sum(secs) / n:.1f} |")
    # the old pipeline's personal relevance score, for reference only (it saw rating examples, so it is not a fair rival)
    old = [articles[k] for k in common if articles[k].get("old_relevance") is not None]
    old_auc = auc([a["old_relevance"] for a in old if a["rating"] >= 3], [a["old_relevance"] for a in old if a["rating"] <= 1])
    lines += ["", f"Reference: the old pipeline's personal relevance score gives AUC {_fmt(old_auc)} on the same articles "
                  "(it was tuned to these ratings, so it is not a fair rival)."]
    # what the production thresholds do to each rating group (top = 5, good = 3, skip = 1)
    lines += ["", "What the production thresholds do, as a share of each rating group (top / good / skip):", "",
              "| Model | Admitted to the pool | Quality 4+ (eligible for back-dated and explore) | Flagged promotional |", "|---|---|---|---|"]
    for model in models:
        rows = [(articles[k], grades[model][k]) for k in common]
        cells = []
        for pred in (admitted, lambda d: d["quality"] >= 4, lambda d: d["is_promotional"]):
            parts = []
            for lo, hi in ((5, 5), (2, 4), (0, 1)):
                grp = [r for r in rows if lo <= r[0]["rating"] <= hi]
                parts.append(f"{sum(1 for r in grp if pred(r[1]['data'])) / len(grp) * 100:.0f}%" if grp else "n/a")
            cells.append(" / ".join(parts))
        lines.append(f"| {model} | " + " | ".join(cells) + " |")
    if len(models) == 2:
        a, b = models  # a: the cheaper candidate; b: the reference
        ga, gb = grades[a], grades[b]
        dom = [ga[k]["data"]["domain"] == gb[k]["data"]["domain"] for k in common]
        jac = []
        for k in common:
            ta, tb = set(ga[k]["data"]["topics"]), set(gb[k]["data"]["topics"])
            jac.append(len(ta & tb) / len(ta | tb) if ta | tb else 1.0)
        pro = [ga[k]["data"]["is_promotional"] == gb[k]["data"]["is_promotional"] for k in common]
        qd = [abs(ga[k]["data"]["quality"] - gb[k]["data"]["quality"]) for k in common]
        n = len(common) or 1
        lines += ["", f"Agreement between {a} and {b}: same domain {sum(dom) / n * 100:.0f}%, topic overlap (Jaccard) {sum(jac) / n:.2f}, "
                      f"same promotional flag {sum(pro) / n * 100:.0f}%, same quality {sum(1 for d in qd if d == 0) / n * 100:.0f}%, "
                      f"within one point {sum(1 for d in qd if d <= 1) / n * 100:.0f}%."]
        sa, sb = summary[a], summary[b]
        if sa["auc"] is not None and sb["auc"] is not None:
            auc_ok = sa["auc"] >= sb["auc"] - AUC_MARGIN
            unv_ok = (sa["unverified"] or 0) <= (sb["unverified"] or 0) + UNVERIFIED_MARGIN
            lines += ["", "## Decision (rule fixed before running)",
                      f"- {a} AUC {_fmt(sa['auc'])} vs {b} {_fmt(sb['auc'])}: within {AUC_MARGIN}? {'yes' if auc_ok else 'no'}",
                      f"- Unverified-number share: {a} {_fmt((sa['unverified'] or 0) * 100, 0)}% vs {b} {_fmt((sb['unverified'] or 0) * 100, 0)}%: "
                      f"at most {UNVERIFIED_MARGIN * 100:.0f} points worse? {'yes' if unv_ok else 'no'}"]
            ci = boot_auc_diff(common, ga, gb, articles)
            if ci:
                lines.append(f"- Context, not part of the rule: a paired bootstrap puts {a} minus {b} AUC between {ci[0]:+.2f} and {ci[1]:+.2f} (95%).")
            lines.append(f"- **Use {a if auc_ok and unv_ok else b}.**")
    report = "\n".join(lines) + "\n"
    (data / "report.md").write_text(report, encoding="utf-8")
    print(report)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--data", type=Path, default=DEFAULT_DATA, help="private working folder (default: data/model-choice)")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="re-fetch the rated articles")
    f.add_argument("--db", type=Path, required=True, help="the old pipeline's SQLite database with the ratings")
    g = sub.add_parser("grade", help="grade every fetched article with each model (resumes where it stopped)")
    g.add_argument("--models", default="haiku,sonnet", help="comma-separated; the cheaper candidate first")
    g.add_argument("--limit", type=int)
    r = sub.add_parser("report", help="write report.md from the saved grades")
    r.add_argument("--models", default="haiku,sonnet", help="comma-separated; the cheaper candidate first")
    a = p.parse_args()
    a.data.mkdir(parents=True, exist_ok=True)
    if a.cmd == "fetch":
        cmd_fetch(a.db, a.data)
    elif a.cmd == "grade":
        cmd_grade(a.data, a.models.split(","), a.limit)
    else:
        cmd_report(a.data, a.models.split(","))


if __name__ == "__main__":
    main()
