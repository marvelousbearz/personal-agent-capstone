"""Small shared contracts for ingestion, state, presentation, and evaluation."""

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Source:
    id: str
    url: str
    name: str
    kind: str = "feed"


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    url: str
    source_id: str
    source_name: str
    source_url: str
    published_at: str | None
    fetched_at: str
    excerpt: str
    content_hash: str
    kind: str = "feed"
    evidence_kind: str = "feed_excerpt"
    provenance: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SourceStatus:
    source_id: str
    source_name: str
    url: str
    status: str
    checked_at: str
    item_count: int = 0
    message: str = ""


@dataclass
class RefreshBatch:
    articles: list[Article] = field(default_factory=list)
    statuses: list[SourceStatus] = field(default_factory=list)


DEFAULT_INTERESTS = ("AI agents", "evaluation", "multimodal AI")
ALGORITHM_VERSION = "discover-2"
