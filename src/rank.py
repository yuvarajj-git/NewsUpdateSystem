from __future__ import annotations

from datetime import datetime
from typing import Any

from src.models import Candidate

SECTION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "B": ("war", "ceasefire", "sanctions", "summit", "trade", "tariff", "un", "nato", "china", "us", "oil"),
    "C": ("parliament", "supreme court", "cabinet", "bill", "defence", "tax", "policy", "centre", "india"),
    "D": ("tamil nadu", "chennai", "coimbatore", "madurai", "assembly", "metro", "rain", "imd", "tn"),
    "E": ("rbi", "sebi", "nifty", "sensex", "ipo", "gdp", "inflation", "rupee", "yield", "f&o", "nse", "bse", "quarter"),
    "F": ("isro", "nasa", "study", "trial", "discovery", "ai", "vaccine", "cricket", "india", "space", "climate"),
}


def score_candidate(cand: Candidate, now_ts: float) -> float:
    age_hours = max(0.0, (now_ts - cand.published_ts) / 3600.0)
    recency = max(0.2, 1.0 - (age_hours / 30.0))
    corroboration_bonus = 1.0 + 0.35 * max(0, len({u["source"] for u in cand.cluster_urls}) - 1)
    official_bonus = 1.25 if cand.official else 1.0
    text_blob = f"{cand.title} {cand.snippet}".lower()
    kw_hits = sum(1 for kw in SECTION_KEYWORDS.get(cand.section, ()) if kw in text_blob)
    kw_bonus = 1.0 + min(0.5, kw_hits * 0.08)
    return round(cand.weight * recency * corroboration_bonus * official_bonus * kw_bonus, 3)


def prerank_by_section(
    candidates: list[Candidate],
    now_ist: datetime,
    sources_cfg: dict[str, Any],
) -> dict[str, list[Candidate]]:
    max_per_sec = int(sources_cfg.get("settings", {}).get("max_candidates_per_section", 45))
    now_ts = now_ist.timestamp()
    grouped: dict[str, list[Candidate]] = {"B": [], "C": [], "D": [], "E": [], "F": []}
    for cand in candidates:
        if cand.section in grouped:
            cand.pre_score = score_candidate(cand, now_ts)
            grouped[cand.section].append(cand)

    for sec in grouped:
        grouped[sec].sort(key=lambda c: c.pre_score, reverse=True)
        grouped[sec] = grouped[sec][:max_per_sec]
    return grouped