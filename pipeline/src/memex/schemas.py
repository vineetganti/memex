"""Shared data shapes: what the grading model must return (validated against these, and sent to
`claude -p --json-schema`) and the source-agnostic Document every source produces."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from memex.taxonomy import DOMAIN_KEYS, TOPIC_KEYS


class Link(BaseModel):
    text: str
    url: str  # canonical form (tracking stripped)


Domain = Literal[*DOMAIN_KEYS]
Topic = Literal[*TOPIC_KEYS]
ItemType = Literal["article", "tool", "paper", "video", "regulation", "filing", "news", "promo", "other"]
Category = Literal["llm_internals", "distributed_systems", "core_engineering", "ai_research", "applied_guide", "case_study",
                   "product_or_business", "other"]


class GradeOut(BaseModel):
    """What the model returns for one article. Reader-independent: what the article is about and how good it is as
    reading, never whether this reader will like it (that is learned from how they read)."""

    domain: Domain
    topics: list[Topic]  # one to three from the domain's list, closest first; empty only when domain is "none"
    category: Category  # what kind of learning material it is
    type: ItemType
    quality: int = Field(ge=1, le=5)
    confidence: Literal["low", "medium", "high"]
    is_promotional: bool
    breakthrough: bool  # the text itself reports a new capability or result that materially changes what is possible
    open_source: bool  # announces or contributes open-source code, models, weights, datasets or standards
    highlight_note: str  # one sentence of evidence from the text; empty when neither flag is set
    summary_2_lines: str
    why_it_matters: str


class Grade(GradeOut):
    """The model's grade plus facts about the document, set by our code and never by the model."""

    doc_id: str
    source: str
    title: str
    url: str


class Document(BaseModel):
    """Source-agnostic unit of content: an RSS item, a sitemap or listing-page entry, a filing. Every stage after
    fetching works on this, so every source plugs in the same way."""

    id: str  # stable: source id plus a hash of the canonical url
    source_id: str  # key in sources.registry
    source_type: Literal["email", "rss", "page"]
    title: str
    url: str
    published: datetime | None = None
    body_text: str
    links: list[Link] = Field(default_factory=list)
    full_text: bool = True  # False when the body is only a summary/teaser
