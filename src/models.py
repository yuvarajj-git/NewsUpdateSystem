from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


VALID_PRIORITIES = ("P0", "P1", "P2", "P3")
VALID_EXTRA_TAGS = ("EXCLUSIVE", "DEVELOPING", "MARKET-MOVING", "OFFICIAL", "BREAKTHROUGH")
VALID_EVIDENCE_STAGES = (
    "early research",
    "clinical trial",
    "regulatory approval",
    "established evidence",
)


@dataclass
class Candidate:
    id: str
    title: str
    url: str
    source: str
    section: str
    weight: int
    language: str
    official: bool
    published_ist: str
    published_ts: float
    snippet: str
    article_text: str = ""
    cluster_ids: list[str] = field(default_factory=list)
    cluster_urls: list[dict[str, str]] = field(default_factory=list)
    pre_score: float = 0.0

    def to_llm_dict(self) -> dict[str, Any]:
        body = self.article_text[:900] if self.article_text else self.snippet[:500]
        return {
            "id": self.id,
            "title": self.title,
            "source": self.source,
            "language": self.language,
            "official": self.official,
            "published_ist": self.published_ist,
            "snippet": body,
            "corroborating_sources": len({u["source"] for u in self.cluster_urls}) if self.cluster_urls else 1,
        }


@dataclass
class Story:
    story_ref: str
    section: str
    candidate_ids: list[str]
    priority: str
    tags: list[str]
    headline: str
    what_happened: str
    why_it_matters: str
    impact: str
    event_time_ist: str
    published_ist: str
    corroborated: bool
    evidence_stage: str | None = None
    links: list[dict[str, str]] = field(default_factory=list)
    validation_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TopFiveItem:
    story_ref: str
    priority: str
    headline: str
    why_it_matters: str
    primary_url: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class WhatToWatch:
    developments: list[str] = field(default_factory=list)
    scheduled_events: list[str] = field(default_factory=list)
    market_watch: str = ""
    uncertainties: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Briefing:
    date_ist: str
    generated_at_ist: str
    data_as_of_ist: str
    provider_used: str
    fallback_banner: str | None
    market_data: dict[str, Any]
    top_5: list[TopFiveItem]
    sections: dict[str, list[Story]]
    what_to_watch: WhatToWatch
    feed_health: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "date_ist": self.date_ist,
            "generated_at_ist": self.generated_at_ist,
            "data_as_of_ist": self.data_as_of_ist,
            "provider_used": self.provider_used,
            "fallback_banner": self.fallback_banner,
            "market_data": self.market_data,
            "top_5": [item.to_dict() for item in self.top_5],
            "sections": {k: [s.to_dict() for s in v] for k, v in self.sections.items()},
            "what_to_watch": self.what_to_watch.to_dict(),
            "feed_health": self.feed_health,
        }