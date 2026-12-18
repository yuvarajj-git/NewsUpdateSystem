from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from src.collect import canonicalize_url
from src.config import IST, SEEN_PATH
from src.models import Candidate


def normalize_title(title: str) -> str:
    t = title.lower()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def load_seen_store(path: Path = SEEN_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"items": [], "notified_dates": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data.setdefault("items", [])
        data.setdefault("notified_dates", [])
        return data
    except Exception:
        return {"items": [], "notified_dates": []}


def save_seen_store(store: dict[str, Any], now_ist: datetime, path: Path = SEEN_PATH) -> None:
    cutoff = now_ist - timedelta(days=14)
    kept_items = []
    for item in store.get("items", []):
        try:
            dt = datetime.fromisoformat(item["seen_at_ist"])
            if dt >= cutoff:
                kept_items.append(item)
        except Exception:
            continue
    cutoff_date = cutoff.strftime("%Y-%m-%d")
    kept_dates = [d for d in store.get("notified_dates", []) if d >= cutoff_date]
    payload = {"items": kept_items, "notified_dates": sorted(set(kept_dates))}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def filter_seen_candidates(
    candidates: list[Candidate],
    store: dict[str, Any],
    now_ist: datetime,
    lookback_days: int = 3,
) -> list[Candidate]:
    cutoff = now_ist - timedelta(days=lookback_days)
    recent_urls: set[str] = set()
    recent_titles: list[str] = []

    for item in store.get("items", []):
        try:
            seen_dt = datetime.fromisoformat(item["seen_at_ist"])
            if seen_dt >= cutoff:
                recent_urls.add(canonicalize_url(item.get("url", "")))
                recent_titles.append(item.get("norm_title", ""))
        except Exception:
            continue

    fresh: list[Candidate] = []
    for cand in candidates:
        c_url = canonicalize_url(cand.url)
        n_title = normalize_title(cand.title)
        if c_url in recent_urls:
            continue
        if any(fuzz.token_sort_ratio(n_title, rt) >= 88 for rt in recent_titles if rt):
            continue
        fresh.append(cand)
    return fresh


def cluster_and_dedupe(candidates: list[Candidate], similarity_threshold: int = 80) -> list[Candidate]:
    """Dedupe exact URLs and cluster similar headlines across independent sources."""
    url_seen: set[str] = set()
    unique: list[Candidate] = []
    for cand in sorted(candidates, key=lambda c: (c.weight, c.published_ts), reverse=True):
        c_url = canonicalize_url(cand.url)
        if c_url in url_seen:
            continue
        url_seen.add(c_url)
        cand.url = c_url
        unique.append(cand)

    clusters: list[Candidate] = []
    cluster_norms: list[str] = []

    for cand in unique:
        n_title = normalize_title(cand.title)
        matched_idx: int | None = None
        for idx, rep_norm in enumerate(cluster_norms):
            if cand.section == clusters[idx].section and fuzz.token_set_ratio(n_title, rep_norm) >= similarity_threshold:
                matched_idx = idx
                break

        if matched_idx is None:
            cand.cluster_ids = [cand.id]
            cand.cluster_urls = [{"source": cand.source, "url": cand.url}]
            clusters.append(cand)
            cluster_norms.append(n_title)
        else:
            rep = clusters[matched_idx]
            rep.cluster_ids.append(cand.id)
            if not any(u["url"] == cand.url for u in rep.cluster_urls):
                rep.cluster_urls.append({"source": cand.source, "url": cand.url})
            # Merge snippet context slightly if from distinct source
            if cand.source != rep.source and cand.snippet and len(rep.snippet) < 750:
                rep.snippet = f"{rep.snippet} | [{cand.source}] {cand.snippet[:220]}"

    return clusters


def record_published_stories(
    store: dict[str, Any],
    briefing_sections: dict[str, list[Any]],
    now_ist: datetime,
) -> None:
    iso_now = now_ist.isoformat()
    for stories in briefing_sections.values():
        for story in stories:
            url = story.links[0]["url"] if story.links else ""
            store.setdefault("items", []).append(
                {
                    "url": canonicalize_url(url),
                    "norm_title": normalize_title(story.headline),
                    "seen_at_ist": iso_now,
                }
            )