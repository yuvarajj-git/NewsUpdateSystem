from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urlparse

import httpx
from rapidfuzz import fuzz

from src.config import SECTION_QUOTAS
from src.dedupe import normalize_title
from src.models import (
    VALID_EVIDENCE_STAGES,
    VALID_EXTRA_TAGS,
    VALID_PRIORITIES,
    Candidate,
    Story,
    TopFiveItem,
    WhatToWatch,
)

logger = logging.getLogger(__name__)


def _domain_of(url: str) -> str:
    return urlparse(url).netloc.lower().lstrip("www.")


def _is_official_domain(url: str, official_domains: list[str]) -> bool:
    dom = _domain_of(url)
    if dom.endswith(".gov.in") or dom.endswith(".nic.in"):
        return True
    return any(dom == od or dom.endswith("." + od) for od in official_domains)


def _is_journal_domain(url: str, journal_domains: list[str]) -> bool:
    dom = _domain_of(url)
    return any(dom == jd or dom.endswith("." + jd) for jd in journal_domains)


def _extract_market_numbers(market_data: dict[str, Any]) -> set[str]:
    nums: set[str] = set()
    for item in market_data.get("indicators", {}).values():
        for key in ("price", "change_pct"):
            val = item.get(key)
            if val is not None:
                nums.add(str(abs(float(val))).rstrip("0").rstrip("."))
                nums.add(f"{float(val):.2f}".rstrip("0").rstrip("."))
                nums.add(f"{abs(float(val)):,.2f}".replace(",", ""))
    return nums


def _check_finance_numbers(
    story_text: str,
    cands: list[Candidate],
    market_nums: set[str],
) -> list[str]:
    cand_blob = " ".join(f"{c.title} {c.snippet} {c.article_text}" for c in cands).replace(",", "")
    cand_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", cand_blob))
    allowed = cand_nums | market_nums

    clean_story = story_text.replace(",", "")
    suspect: list[str] = []
    # Check percentages, currency-tagged figures, and decimals
    patterns = [
        r"(?:₹|\$|rs\.?|inr|usd)\s*(\d+(?:\.\d+)?)",
        r"(\d+(?:\.\d+)?)\s*(?:%|percent|bps|crore|lakh|billion|million)",
        r"\b(\d+\.\d+)\b",
    ]
    for pat in patterns:
        for m in re.findall(pat, clean_story, flags=re.IGNORECASE):
            norm = m.lstrip("0") or "0"
            if norm not in allowed and m not in allowed:
                suspect.append(m)
    return sorted(set(suspect))


def validate_section_stories(
    section: str,
    raw_json: dict[str, Any],
    cand_map: dict[str, Candidate],
    sources_cfg: dict[str, Any],
    market_data: dict[str, Any],
    seen_urls_global: set[str],
    seen_titles_global: list[str],
    breakthrough_count: int,
    verify_urls: bool = False,
) -> tuple[list[Story], int]:
    raw_stories = raw_json.get("stories", [])
    if not isinstance(raw_stories, list):
        raise ValueError(f"Section {section} 'stories' is not a list")

    quota = SECTION_QUOTAS.get(section, 10)
    official_domains = sources_cfg.get("official_domains", [])
    journal_domains = sources_cfg.get("research_journal_domains", [])
    market_nums = _extract_market_numbers(market_data) if section == "E" else set()

    validated: list[Story] = []
    for item in raw_stories:
        if len(validated) >= quota:
            break
        if not isinstance(item, dict):
            continue

        cids = [cid for cid in item.get("candidate_ids", []) if cid in cand_map]
        if not cids:
            logger.warning("Dropping story in %s with no valid candidate_ids", section)
            continue

        cands = [cand_map[cid] for cid in cids]
        # Collect real URLs from candidate table (including cluster corroboration URLs)
        links: list[dict[str, str]] = []
        seen_sources: set[str] = set()
        for c in cands:
            for u in (c.cluster_urls or [{"source": c.source, "url": c.url}]):
                if u["url"] not in {l["url"] for l in links} and (u["source"] not in seen_sources or not links):
                    links.append({"source": u["source"], "url": u["url"]})
                    seen_sources.add(u["source"])
                if len(links) >= 2:
                    break
            if len(links) >= 2:
                break

        primary_url = links[0]["url"]
        headline = str(item.get("headline") or cands[0].title).strip()
        norm_head = normalize_title(headline)

        # Prevent cross-section duplicates
        if primary_url in seen_urls_global:
            continue
        if any(fuzz.token_sort_ratio(norm_head, st) >= 86 for st in seen_titles_global):
            continue

        priority = str(item.get("priority", "P2")).upper().strip()
        if priority not in VALID_PRIORITIES:
            priority = "P2"

        corroborated = len({l["source"] for l in links}) >= 2
        raw_tags = [str(t).upper().strip() for t in item.get("tags", []) if isinstance(t, str)]
        clean_tags: list[str] = []
        notes: list[str] = []

        cand_text_blob = " ".join(f"{c.title} {c.snippet}" for c in cands).lower()
        for tag in raw_tags:
            if tag not in VALID_EXTRA_TAGS or tag in clean_tags:
                continue
            if tag == "OFFICIAL":
                if any(_is_official_domain(l["url"], official_domains) or c.official for l in links for c in cands):
                    clean_tags.append(tag)
                else:
                    notes.append("Stripped OFFICIAL tag (non-official domain)")
            elif tag == "EXCLUSIVE":
                if "exclusive" in cand_text_blob:
                    clean_tags.append(tag)
                else:
                    notes.append("Stripped EXCLUSIVE tag (not publisher-labelled)")
            elif tag == "BREAKTHROUGH":
                if section == "F" and breakthrough_count < 2 and any(_is_journal_domain(l["url"], journal_domains) for l in links):
                    clean_tags.append(tag)
                    breakthrough_count += 1
                else:
                    notes.append("Stripped BREAKTHROUGH tag (requires primary journal source, max 2/day)")
            elif tag == "MARKET-MOVING":
                if section == "E" or (section in ("B", "C") and priority in ("P0", "P1")):
                    clean_tags.append(tag)
            elif tag == "DEVELOPING":
                clean_tags.append(tag)

        what_happened = str(item.get("what_happened") or "").strip()
        why_it_matters = str(item.get("why_it_matters") or "").strip()
        impact = str(item.get("impact") or "").strip()

        if not corroborated and priority in ("P0", "P1") and "single source" not in impact.lower():
            impact = f"{impact} [Single source / unverified]".strip()

        if section == "E":
            ungrounded = _check_finance_numbers(
                f"{headline} {what_happened} {why_it_matters} {impact}",
                cands,
                market_nums,
            )
            if ungrounded:
                notes.append(f"Ungrounded numeric figure(s) flagged: {', '.join(ungrounded)}")

        evidence_stage = item.get("evidence_stage")
        if section == "F" and evidence_stage is not None:
            ev_norm = str(evidence_stage).strip().lower()
            evidence_stage = ev_norm if ev_norm in VALID_EVIDENCE_STAGES else None
        else:
            evidence_stage = None

        if verify_urls:
            try:
                with httpx.Client(timeout=5, follow_redirects=True) as client:
                    r = client.head(primary_url)
                    if r.status_code >= 400 and r.status_code not in (401, 403, 405):
                        notes.append(f"URL check returned HTTP {r.status_code}")
            except Exception as exc:
                notes.append(f"URL check warning: {str(exc)[:60]}")

        seen_urls_global.add(primary_url)
        seen_titles_global.append(norm_head)
        story_ref = f"{section}-{len(validated) + 1}"

        validated.append(
            Story(
                story_ref=story_ref,
                section=section,
                candidate_ids=cids,
                priority=priority,
                tags=clean_tags,
                headline=headline,
                what_happened=what_happened,
                why_it_matters=why_it_matters,
                impact=impact,
                event_time_ist=str(item.get("event_time_ist") or cands[0].published_ist),
                published_ist=str(item.get("published_ist") or cands[0].published_ist),
                corroborated=corroborated,
                evidence_stage=evidence_stage,
                links=links,
                validation_notes=notes,
            )
        )

    return validated, breakthrough_count


def validate_synthesis(
    raw_syn: dict[str, Any],
    validated_sections: dict[str, list[Story]],
    market_data: dict[str, Any],
) -> tuple[list[TopFiveItem], WhatToWatch]:
    story_index = {
        s.story_ref: s
        for stories in validated_sections.values()
        for s in stories
    }

    top_5: list[TopFiveItem] = []
    seen_refs: set[str] = set()
    for item in raw_syn.get("top_5", []):
        if not isinstance(item, dict):
            continue
        ref = str(item.get("story_ref", "")).strip()
        if ref in story_index and ref not in seen_refs:
            st = story_index[ref]
            seen_refs.add(ref)
            top_5.append(
                TopFiveItem(
                    story_ref=ref,
                    priority=st.priority,
                    headline=st.headline,
                    why_it_matters=str(item.get("why_it_matters") or st.why_it_matters).strip(),
                    primary_url=st.links[0]["url"] if st.links else "",
                    source=st.links[0]["source"] if st.links else "",
                )
            )
        if len(top_5) >= 5:
            break

    wtw_raw = raw_syn.get("what_to_watch", {}) if isinstance(raw_syn.get("what_to_watch"), dict) else {}
    wtw = WhatToWatch(
        developments=[str(x) for x in wtw_raw.get("developments", [])[:3]],
        scheduled_events=[str(x) for x in wtw_raw.get("scheduled_events", [])[:8]],
        market_watch=str(wtw_raw.get("market_watch") or "").strip(),
        uncertainties=[str(x) for x in wtw_raw.get("uncertainties", [])[:4]],
    )
    return top_5, wtw