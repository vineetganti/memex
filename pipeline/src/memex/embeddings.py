"""Local text embeddings, and the two free checks they allow before anything is fetched or sent to Claude.

- embed: fastembed runs BAAI/bge-small-en-v1.5 on the CPU (about 70 MB, downloaded once into data/models). Each text
  becomes 384 numbers of unit length, so a dot product is the cosine similarity.
- the domain gate: a candidate's title and snippet must be closer to the owner's domains (the topic descriptions and
  example headlines in taxonomy.py) than to the subjects outside them (taxonomy.OFF_DOMAIN), by at least GATE_MARGIN.
- near-duplicates: a title that says the same thing as one already in the pool (similarity at least
  DUPLICATE_SIMILARITY, and no clash of numbers) is not graded again.

The thresholds were calibrated by evals/domain_gate.py (results in evals/README.md). Called by daily.py; the ranker
(phase 3) reads the article vectors stored in the pool."""
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from memex.config import settings
from memex.parse.html_to_text import html_to_text
from memex.taxonomy import ANCHORS, DOMAINS, OFF_DOMAIN

MODEL = "BAAI/bge-small-en-v1.5"
DIM = 384
GATE_MARGIN = 0.0  # keeps 97% of in-domain headlines and stops about 30% of the rest (evals/README.md)
DUPLICATE_SIMILARITY = 0.92
SNIPPET_CHARS = 300

Embed = Callable[[Sequence[str]], np.ndarray]


class FastEmbed:
    """The local model, loaded on first use (a few seconds; the first time it also downloads)."""

    def __init__(self, cache_dir: Path | None = None):
        self.cache_dir = cache_dir or settings.model_cache
        self._model = None

    def __call__(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, DIM), np.float32)
        if self._model is None:
            from fastembed import (
                TextEmbedding,  # imported here: onnxruntime takes a moment to load
            )

            self._model = TextEmbedding(MODEL, cache_dir=str(self.cache_dir))
        return np.asarray(list(self._model.embed(list(texts), batch_size=64)), dtype=np.float32)


_model: FastEmbed | None = None


def default_embed(texts: Sequence[str]) -> np.ndarray:
    """The shared model. Tests replace this with a stand-in (tests/conftest.py), so they never load it."""
    global _model
    _model = _model or FastEmbed()
    return _model(texts)


def plain(snippet: str) -> str:
    """A feed snippet as one line of plain text (feeds put HTML in it)."""
    text = html_to_text(snippet) if "<" in snippet else snippet
    return re.sub(r"\s+", " ", text).strip()


def gate_text(title: str, snippet: str = "") -> str:
    """What the gate reads: the title and the start of the snippet."""
    snippet = plain(snippet)[:SNIPPET_CHARS]
    return f"{title.strip()}. {snippet}" if snippet else title.strip()


def article_text(title: str, summary: str) -> str:
    """What an admitted article's vector is made from: its title and the two-line summary from grading."""
    return f"{title.strip()}. {summary.strip()}"


@dataclass(frozen=True)
class GateScore:
    topic: str  # the closest topic
    closest: float  # similarity to it
    off: float  # similarity to the closest subject outside the domains

    @property
    def margin(self) -> float:
        return self.closest - self.off

    @property
    def passes(self) -> bool:
        return self.margin >= GATE_MARGIN


class DomainGate:
    """Scores texts against the owner's domains. Embeds the anchors once."""

    def __init__(self, embed: Embed):
        self.embed = embed
        anchors = [(t, f"{name}: {desc}") for name, topics in DOMAINS.values() for t, desc in topics.items()]
        anchors += [(t, headline) for t, headlines in ANCHORS.items() for headline in headlines]
        self.topic_of = [t for t, _ in anchors]
        self.on = embed([text for _, text in anchors])
        self.off = embed(list(OFF_DOMAIN))

    def score(self, texts: Sequence[str]) -> list[GateScore]:
        if not texts:
            return []
        v = self.embed(texts)
        on, off = v @ self.on.T, v @ self.off.T
        best = on.argmax(axis=1)
        return [GateScore(self.topic_of[b], float(on[i, b]), float(off[i].max())) for i, b in enumerate(best)]


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def numbers(title: str) -> set[str]:
    return set(_NUMBER.findall(title))


class TitleIndex:
    """The titles already in the pool, plus those accepted during this run, for the near-duplicate check.

    Two titles are duplicates when their vectors are at least DUPLICATE_SIMILARITY alike, unless both carry numbers and
    the numbers differ: "Postgres 17 released" and "Postgres 18 released", or issue 45 and 46 of a newsletter, stay apart,
    while "First images from the telescope" and "1st images from the telescope" do not."""

    def __init__(self, keys: list[str], titles: list[str], vectors: np.ndarray):
        self.keys, self.titles = list(keys), list(titles)
        self.base = vectors.reshape(-1, DIM).astype(np.float32)
        self.added: list[np.ndarray] = []

    def duplicate_of(self, title: str, vector: np.ndarray, *, own_key: str | None = None) -> str | None:
        """The url key of an earlier article with the same title, or None. own_key: the candidate's own key, so a page
        that was updated is not a duplicate of its older self."""
        if not self.keys:
            return None
        sims = self.base @ vector
        if self.added:
            sims = np.concatenate([sims, np.vstack(self.added) @ vector])
        for i in np.argsort(-sims):
            if sims[i] < DUPLICATE_SIMILARITY:
                break
            if self.keys[i] == own_key:
                continue
            ours, theirs = numbers(title), numbers(self.titles[i])
            if not (ours and theirs and ours != theirs):
                return self.keys[i]
        return None

    def add(self, key: str, title: str, vector: np.ndarray) -> None:
        self.keys.append(key)
        self.titles.append(title)
        self.added.append(vector.reshape(1, DIM).astype(np.float32))
