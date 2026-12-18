from __future__ import annotations

from typing import Any

from src.config import SECTION_QUOTAS
from src.market import format_market_oneliner
from src.models import Candidate


def rules_based_section(section: str, candidates: list[Candidate]) -> dict[str, Any]:
    quota = SECTION_QUOTAS.get(section, 10)
    picked = candidates[:quota]
    stories = []
    for cand in picked:
        corroborated = len({u["source"] for u in cand.cluster_urls}) >= 2
        tags: list[str] = []
        if cand.official:
            tags.append("OFFICIAL")
        if section == "E":
            tags.append("MARKET-MOVING")
        priority = "P1" if (cand.official or corroborated) else "P2"
        snippet = cand.snippet or "Summary unavailable; read full publisher report via source link."
        stories.append(
            {
                "candidate_ids": [cand.id],
                "priority": priority,
                "tags": tags,
                "headline": cand.title,
                "what_happened": snippet[:320],
                "why_it_matters": f"Reported by {cand.source} (rules-ranked fallback).",
                "impact": "Confirmed details only; open source link for full context.",
                "event_time_ist": cand.published_ist,
                "published_ist": cand.published_ist,
                "corroborated": corroborated,
                "evidence_stage": None,
            }
        )
    return {"stories": stories}


def rules_based_synthesis(
    validated_sections: dict[str, list[Any]],
    market_data: dict[str, Any],
    calendar_events: list[dict[str, Any]],
) -> dict[str, Any]:
    all_stories = []
    for sec in ("E", "C", "B", "D", "F"):
        all_stories.extend(validated_sections.get(sec, []))

    prio_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    all_stories.sort(key=lambda s: (prio_rank.get(s.priority, 9), 0 if s.corroborated else 1))

    top_5 = [
        {
            "story_ref": s.story_ref,
            "why_it_matters": s.why_it_matters or s.what_happened[:140],
        }
        for s in all_stories[:5]
    ]
    devs = [s.headline for s in all_stories[:3]]
    sched = [f"{e['date']}: {e['title']} ({e.get('category', 'Event')})" for e in calendar_events]
    return {
        "top_5": top_5,
        "what_to_watch": {
            "developments": devs,
            "scheduled_events": sched,
            "market_watch": format_market_oneliner(market_data),
            "uncertainties": [
                "AI synthesis was unavailable; stories ranked deterministically by source weight and recency."
            ],
        },
    }