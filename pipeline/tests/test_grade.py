"""The grading contract: the prompt lists every domain and topic, the schema accepts nothing else, and the admission rule."""
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from memex.schemas import GradeOut
from memex.summarize.grade import admit
from memex.summarize.prompts import GRADE_SYSTEM
from memex.taxonomy import ANCHORS, DOMAINS, TOPIC_DOMAIN, TOPIC_KEYS, TOPIC_LABELS


def out(**kw):
    base = dict(domain="systems", topics=["databases"], category="core_engineering", type="article", quality=4, confidence="high",
                is_promotional=False, breakthrough=False, open_source=False, highlight_note="", summary_2_lines="s", why_it_matters="w")
    return GradeOut(**{**base, **kw})


def test_every_topic_belongs_to_one_domain_and_the_prompt_lists_them_all():
    assert len(TOPIC_KEYS) == len(set(TOPIC_KEYS)) == len(TOPIC_DOMAIN)
    for key, (name, topics) in DOMAINS.items():
        assert f"  {key} = {name}; topics: " in GRADE_SYSTEM
        assert all(f"{t} (" in GRADE_SYSTEM for t in topics)



def test_every_topic_has_a_label_and_gate_headlines_and_the_app_shows_the_same_labels():
    assert set(TOPIC_LABELS) == set(ANCHORS) == set(TOPIC_KEYS)
    app = (Path(__file__).parents[2] / "app" / "src" / "lib" / "topics.ts").read_text(encoding="utf-8")
    body = app.split("TOPIC_LABELS: Record<string, string> = {", 1)[1].split("};", 1)[0]
    pairs = re.findall(r'"?([a-z-]+)"?:\s*"([^"]*)"', body)
    assert dict(pairs) == TOPIC_LABELS, "app/src/lib/topics.ts must match TOPIC_LABELS in taxonomy.py"

def test_the_schema_rejects_unknown_domains_topics_and_out_of_range_values():
    for bad in (dict(domain="sports"), dict(topics=["football"]), dict(quality=0), dict(quality=6), dict(confidence="certain")):
        with pytest.raises(ValidationError):
            out(**bad)


def test_admission_rule():
    assert admit(out()) is None
    assert admit(out(quality=3, confidence="medium")) is None
    assert admit(out(domain="none", topics=[])) == "off_domain"
    assert admit(out(quality=2)) == "low_quality"
    assert admit(out(confidence="low")) == "low_confidence"
    assert admit(out(is_promotional=True)) == "promotional"
    assert admit(out(is_promotional=True, open_source=True)) is None  # an open-source release is worth it even from a vendor
    assert admit(out(is_promotional=True, breakthrough=True)) is None


def run_grade_command(monkeypatch, capsys, fetched, grade_out=None):
    """`memex grade URL` with the page fetch and the model call replaced."""
    from memex import cli
    from memex.schemas import Grade
    from memex.sources import article
    from memex.summarize import grade as grade_module

    calls = []

    def fake_grade(doc, model=None):
        calls.append((doc, model))
        return Grade(**(grade_out or out()).model_dump(), doc_id=doc.id, source=doc.source_id, title=doc.title, url=doc.url)

    monkeypatch.setattr(article, "fetch_article", lambda url: fetched)
    monkeypatch.setattr(grade_module, "grade_article", fake_grade)
    monkeypatch.setattr("sys.argv", ["memex", "grade", "https://x.dev/post", "--model", "sonnet"])
    cli.main()
    return calls, capsys.readouterr().out


def test_grade_command_prints_the_grade_the_number_check_and_the_decision(monkeypatch, capsys):
    from memex.sources.article import Fetched

    text = "Latency fell by 42 percent after the change. " * 40
    calls, printed = run_grade_command(monkeypatch, capsys, Fetched(text, "ok", "Page title"),
                                       out(summary_2_lines="Latency fell 99 percent.", is_promotional=True))
    (doc, model), = calls
    assert (doc.title, doc.url, doc.source_id, model) == ("Page title", "https://x.dev/post", "manual", "sonnet")
    assert doc.id.startswith("manual:") and doc.body_text == text
    assert '"domain": "systems"' in printed and '"title": "Page title"' in printed
    assert "does not support: 99" in printed and "Kept out of the pool: promotional" in printed


def test_grade_command_stops_with_the_reason_when_the_page_cannot_be_used(monkeypatch, capsys):
    from memex.sources.article import Fetched

    with pytest.raises(SystemExit, match="paywalled"):
        run_grade_command(monkeypatch, capsys, Fetched(None, "paywalled"))
