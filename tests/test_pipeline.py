from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta

from src.collect import canonicalize_url
from src.config import IST, ROOT_DIR, load_sources_config
from src.dedupe import cluster_and_dedupe, filter_seen_candidates
from src.market import format_market_oneliner
from src.models import Candidate
from src.render import render_html
from src.validate import validate_section_stories, validate_synthesis
from src.models import Briefing, WhatToWatch


def _load_fixture_candidates() -> list[Candidate]:
    raw = json.loads((ROOT_DIR / "tests" / "fixtures" / "sample_candidates.json").read_text(encoding="utf-8"))
    return [Candidate(**c) for c in raw]


def test_canonical_url_strips_tracking():
    u = "https://www.TheHindu.com/news/item/?utm_source=x&fbclid=123&id=9"
    assert canonicalize_url(u) == "https://www.thehindu.com/news/item?id=9"


def test_cluster_corroborates_rbi_story():
    cands = _load_fixture_candidates()
    clustered = cluster_and_dedupe(cands, similarity_threshold=60)
    rbi = [c for c in clustered if c.section == "E"]
    assert len(rbi) == 1
    assert len({u["source"] for u in rbi[0].cluster_urls}) == 2


def test_seen_filter_skips_recent():
    now = datetime.now(IST)
    cands = _load_fixture_candidates()
    store = {
        "items": [
            {
                "url": "https://rbi.org.in/pressrelease/123",
                "norm_title": "rbi keeps repo rate unchanged",
                "seen_at_ist": (now - timedelta(days=1)).isoformat(),
            }
        ],
        "notified_dates": [],
    }
    fresh = filter_seen_candidates(cands, store, now, lookback_days=3)
    assert all(c.id != "c0001" for c in fresh)


def test_tag_enforcement_and_finance_number_check():
    sources_cfg = load_sources_config()
    market_data = json.loads((ROOT_DIR / "tests" / "fixtures" / "sample_market.json").read_text(encoding="utf-8"))
    cands = _load_fixture_candidates()
    cand_map = {c.id: c for c in cands}

    raw_e = {
        "stories": [
            {
                "candidate_ids": ["c0001"],
                "priority": "P1",
                "tags": ["OFFICIAL", "EXCLUSIVE", "BREAKTHROUGH", "MARKET-MOVING"],
                "headline": "RBI keeps rate at 6.5%",
                "what_happened": "RBI held repo rate at 6.5% while NIFTY 50 closed at 24350.5.",
                "why_it_matters": "Borrowing costs remain stable; ungrounded figure 99.99%.",
                "impact": "Neutral near-term bond impact.",
                "event_time_ist": "01 May 2026, 05:30 IST",
                "published_ist": "01 May 2026, 05:30 IST",
            },
            {
                "candidate_ids": ["nonexistent_id"],
                "priority": "P0",
                "tags": [],
                "headline": "Hallucinated story",
                "what_happened": "Fake",
                "why_it_matters": "Fake",
                "impact": "Fake",
            },
        ]
    }
    stories, bt_count = validate_section_stories(
        "E", raw_e, cand_map, sources_cfg, market_data, set(), [], 0
    )
    assert len(stories) == 1
    assert "OFFICIAL" in stories[0].tags
    assert "MARKET-MOVING" in stories[0].tags
    assert "EXCLUSIVE" not in stories[0].tags
    assert "BREAKTHROUGH" not in stories[0].tags
    assert bt_count == 0
    assert any("99.99" in n for n in stories[0].validation_notes)


def test_breakthrough_allowed_for_nature_and_capped():
    sources_cfg = load_sources_config()
    market_data = {"indicators": {}}
    cands = _load_fixture_candidates()
    cand_map = {c.id: c for c in cands}
    raw_f = {
        "stories": [
            {
                "candidate_ids": ["c0004"],
                "priority": "P2",
                "tags": ["BREAKTHROUGH"],
                "headline": "Exoplanet water vapour detected",
                "what_happened": "Detected in Nature study.",
                "why_it_matters": "Advances atmospheric science.",
                "impact": "Early research.",
                "evidence_stage": "early research",
            }
        ]
    }
    stories, bt_count = validate_section_stories(
        "F", raw_f, cand_map, sources_cfg, market_data, set(), [], 0
    )
    assert "BREAKTHROUGH" in stories[0].tags
    assert bt_count == 1


def test_market_oneliner_handles_unavailable():
    market_data = json.loads((ROOT_DIR / "tests" / "fixtures" / "sample_market.json").read_text(encoding="utf-8"))
    line = format_market_oneliner(market_data)
    assert "NIFTY 24350.5 (+0.45%)" in line


def test_render_html_and_dry_run_cli():
    b = Briefing(
        date_ist="2026-05-01",
        generated_at_ist="01 May 2026, 06:15 IST",
        data_as_of_ist="06:15 IST",
        provider_used="rules-fallback",
        fallback_banner="AI summaries unavailable today",
        market_data={"indicators": {}},
        top_5=[],
        sections={"B": [], "C": [], "D": [], "E": [], "F": []},
        what_to_watch=WhatToWatch(),
    )
    out = render_html(b)
    assert "Daily News Briefing — 2026-05-01" in out
    assert "Data as of 06:15 IST" in out

    proc = subprocess.run(
        [sys.executable, "-m", "src.main", "--dry-run"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr