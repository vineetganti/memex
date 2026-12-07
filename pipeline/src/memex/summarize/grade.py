"""Grades one article with Claude (domain, topics, quality 1-5, a two-line summary) and decides whether it enters the
pool. The url, title and ids come from the document, never from the model.

Called by: daily.py for every new article, cli.py (`memex grade URL`) and evals/model_choice.py."""
from urllib.parse import urlsplit

from memex.config import settings
from memex.schemas import Document, Grade, GradeOut
from memex.summarize.backend import ClaudeCliBackend, LLMBackend
from memex.summarize.prompts import GRADE_MAX_CHARS, GRADE_SYSTEM, TRUNCATION_MARK
from memex.taxonomy import TOPIC_DOMAIN

MAX_TOPICS = 3
ADMIT_MIN_QUALITY = 3


def clip(text: str) -> str:
    return text if len(text) <= GRADE_MAX_CHARS else text[:GRADE_MAX_CHARS] + TRUNCATION_MARK


def user_message(title: str, url: str, text: str) -> str:
    return f"Source: {urlsplit(url).netloc}\nTitle: {title}\nURL: {url}\n\n--- ARTICLE TEXT ---\n{clip(text)}\n"


def grade_article(doc: Document, backend: LLMBackend | None = None, model: str | None = None) -> Grade:
    """One model call. Raises LLMError when the call fails and pydantic's ValidationError when the answer breaks the schema."""
    backend = backend or ClaudeCliBackend()
    result = backend.run(system=GRADE_SYSTEM, prompt=user_message(doc.title, doc.url, doc.body_text),
                         schema=GradeOut.model_json_schema(), model=model or settings.grade_model, effort="low")
    out = GradeOut.model_validate(result.data)
    topics = [t for t in out.topics if TOPIC_DOMAIN[t] == out.domain][:MAX_TOPICS]  # only the chosen domain's topics
    return Grade(**(out.model_dump() | {"topics": topics}), doc_id=doc.id, source=doc.source_id, title=doc.title, url=doc.url)


def admit(grade: GradeOut) -> str | None:
    """Why a graded article stays out of the pool, or None when it is admitted.

    On the owner's 93 rated articles (evals/README.md) this rule kept 91% of their top and 83% of their good articles,
    and 41% of the ones they skipped. Dropping the promotional check let in 59% of the skipped ones for 3 points more
    of the good ones, so it stays."""
    if grade.domain == "none":
        return "off_domain"
    if grade.quality < ADMIT_MIN_QUALITY:
        return "low_quality"
    if grade.confidence == "low":
        return "low_confidence"
    if grade.is_promotional and not (grade.breakthrough or grade.open_source):
        return "promotional"
    return None
