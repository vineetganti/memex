"""The model call that grades one article: a validated TriageItem whose url and ids come from the document."""
from memex.config import settings
from memex.schemas import Document, TriageBatch, TriageItem
from memex.summarize.backend import ClaudeCliBackend, LLMBackend
from memex.summarize.prompts import DOC_TRIAGE_SYSTEM, MAX_BODY_CHARS, TRUNCATION_MARK


def _clip(text: str) -> str:
    return text if len(text) <= MAX_BODY_CHARS else text[:MAX_BODY_CHARS] + TRUNCATION_MARK


def triage_document(doc: Document, backend: LLMBackend | None = None, model: str | None = None, examples: str = "") -> TriageItem | None:
    """Pass 1 for a single-article document (RSS item etc.). The item's url and ids come from the document, never the model."""
    backend = backend or ClaudeCliBackend()
    result = backend.run(
        system=DOC_TRIAGE_SYSTEM,
        prompt=f"Source: {doc.source_id}\nTitle: {doc.title}\nURL: {doc.url}\n\n--- ARTICLE TEXT ---\n{_clip(doc.body_text)}\n{examples}",
        schema=TriageBatch.model_json_schema(),
        model=model or settings.triage_model,
        effort="low",
    )
    batch = TriageBatch.model_validate(result.data)
    if not batch.items:
        return None
    # url and title are facts about the document, not model output: a link's headline must be the article's own
    first = batch.items[0].model_dump() | {"url": doc.url, "title": doc.title}
    return TriageItem(**first, doc_id=doc.id, source=doc.source_id)


