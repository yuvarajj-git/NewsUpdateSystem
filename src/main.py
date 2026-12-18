from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from src.collect import collect_candidates, enrich_top_articles
from src.config import (
    DOCS_DIR,
    IST,
    ROOT_DIR,
    load_calendar_config,
    load_llm_config,
    load_prompt,
    load_sources_config,
)
from src.dedupe import (
    cluster_and_dedupe,
    filter_seen_candidates,
    load_seen_store,
    record_published_stories,
    save_seen_store,
)
from src.llm.base import LLMError
from src.llm.fallback import rules_based_section, rules_based_synthesis
from src.llm.gemini import GeminiClient
from src.llm.groq_compat import OpenAICompatClient
from src.market import fetch_market_data
from src.models import Briefing, Candidate, Story
from src.notify import send_email_backup, send_ntfy
from src.rank import prerank_by_section
from src.render import write_outputs
from src.validate import validate_section_stories, validate_synthesis

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("news_briefing")


def _build_providers(llm_cfg: dict[str, Any]) -> list[tuple[str, Any]]:
    limits = llm_cfg.get("limits", {})
    p_cfg = llm_cfg.get("providers", {})
    chain: list[tuple[str, Any]] = []
    if "primary" in p_cfg:
        g = GeminiClient(p_cfg["primary"], limits)
        if g.available():
            chain.append(("gemini", g))
    for key in ("secondary", "tertiary"):
        if key in p_cfg:
            client = OpenAICompatClient(p_cfg[key], limits)
            if client.available():
                chain.append((client.name, client))
    return chain


def _upcoming_calendar_events(cal_cfg: dict[str, Any], now_ist: datetime) -> list[dict[str, Any]]:
    today = now_ist.date()
    horizon = (now_ist + timedelta(hours=48)).date()
    upcoming = []
    for ev in cal_cfg.get("events", []):
        try:
            d = datetime.strptime(str(ev["date"]), "%Y-%m-%d").date()
            if today <= d <= horizon:
                upcoming.append(ev)
        except Exception:
            continue
    return upcoming


def _wait_until_ist(target_hhmm: str) -> None:
    hh, mm = map(int, target_hhmm.split(":"))
    now = datetime.now(IST)
    target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if now >= target:
        logger.info("Current time %s IST is past %s IST; proceeding immediately.", now.strftime("%H:%M"), target_hhmm)
        return
    wait_sec = (target - now).total_seconds()
    logger.info("Sleeping %.0f seconds until %s IST...", wait_sec, target_hhmm)
    time.sleep(wait_sec)


def run_generation(args: argparse.Namespace) -> dict[str, Any]:
    now_ist = datetime.now(IST)
    sources_cfg = load_sources_config()
    llm_cfg = load_llm_config()
    cal_cfg = load_calendar_config()
    seen_store = load_seen_store()

    if args.dry_run:
        fix_dir = ROOT_DIR / "tests" / "fixtures"
        raw_cands = json.loads((fix_dir / "sample_candidates.json").read_text(encoding="utf-8"))
        candidates = [Candidate(**c) for c in raw_cands]
        market_data = json.loads((fix_dir / "sample_market.json").read_text(encoding="utf-8"))
        feed_health = {"ok": [{"name": "fixture", "items": len(candidates)}], "failed": []}
    else:
        candidates, feed_health = collect_candidates(sources_cfg, now_ist, args.section)
        market_data = fetch_market_data(now_ist)

    lookback = int(sources_cfg.get("settings", {}).get("dedupe_lookback_days", 3))
    fresh = filter_seen_candidates(candidates, seen_store, now_ist, lookback_days=lookback)
    clustered = cluster_and_dedupe(fresh)
    by_section = prerank_by_section(clustered, now_ist, sources_cfg)

    if not args.dry_run:
        enrich_top_articles(by_section, sources_cfg)

    cand_map = {c.id: c for cands in by_section.values() for c in cands}
    providers = [] if (args.no_llm or args.dry_run) else _build_providers(llm_cfg)
    max_calls = int(llm_cfg.get("limits", {}).get("max_calls_per_run", 14))
    max_json_retries = int(llm_cfg.get("limits", {}).get("max_json_retries", 2))
    calls_used = 0

    validated_sections: dict[str, list[Story]] = {}
    seen_urls_global: set[str] = set()
    seen_titles_global: list[str] = []
    breakthrough_count = 0
    providers_used: list[str] = []

    target_sections = [args.section.upper()] if args.section else ["B", "C", "D", "E", "F"]
    for sec in target_sections:
        sec_cands = by_section.get(sec, [])
        if not sec_cands:
            validated_sections[sec] = []
            continue

        prompt = load_prompt(f"section_{sec.lower()}")
        payload_obj: dict[str, Any] = {"candidates": [c.to_llm_dict() for c in sec_cands]}
        if sec == "E":
            payload_obj["market_data"] = market_data
        payload = json.dumps(payload_obj, ensure_ascii=False)

        stories: list[Story] | None = None
        for pname, client in providers:
            if calls_used >= max_calls:
                break
            for _ in range(max_json_retries + 1):
                if calls_used >= max_calls:
                    break
                calls_used += 1
                try:
                    raw = client.generate_json(prompt, payload)
                    stories, breakthrough_count = validate_section_stories(
                        sec,
                        raw,
                        cand_map,
                        sources_cfg,
                        market_data,
                        seen_urls_global,
                        seen_titles_global,
                        breakthrough_count,
                        verify_urls=args.verify_urls,
                    )
                    providers_used.append(pname)
                    break
                except (LLMError, ValueError) as exc:
                    logger.warning("Provider %s section %s error: %s", pname, sec, exc)
                    stories = None
            if stories is not None:
                break

        if stories is None:
            raw_fb = rules_based_section(sec, sec_cands)
            stories, breakthrough_count = validate_section_stories(
                sec,
                raw_fb,
                cand_map,
                sources_cfg,
                market_data,
                seen_urls_global,
                seen_titles_global,
                breakthrough_count,
                verify_urls=False,
            )
            providers_used.append("rules-fallback")

        validated_sections[sec] = stories

    # Synthesis A + G
    cal_events = _upcoming_calendar_events(cal_cfg, now_ist)
    syn_payload = json.dumps(
        {
            "stories": [
                {
                    "story_ref": s.story_ref,
                    "section": s.section,
                    "priority": s.priority,
                    "headline": s.headline,
                    "why_it_matters": s.why_it_matters,
                    "corroborated": s.corroborated,
                }
                for stories in validated_sections.values()
                for s in stories
            ],
            "market_data": market_data,
            "calendar_events": cal_events,
        },
        ensure_ascii=False,
    )
    syn_prompt = load_prompt("synthesis_ag")
    raw_syn: dict[str, Any] | None = None
    for pname, client in providers:
        if calls_used >= max_calls:
            break
        calls_used += 1
        try:
            raw_syn = client.generate_json(syn_prompt, syn_payload)
            break
        except Exception as exc:
            logger.warning("Synthesis via %s failed: %s", pname, exc)

    if raw_syn is None:
        raw_syn = rules_based_synthesis(validated_sections, market_data, cal_events)

    top_5, wtw = validate_synthesis(raw_syn, validated_sections, market_data)
    used_set = sorted(set(providers_used)) or ["rules-fallback"]
    fallback_banner = (
        "AI summaries unavailable today — showing rules-ranked headlines and publisher snippets."
        if used_set == ["rules-fallback"]
        else None
    )

    briefing = Briefing(
        date_ist=now_ist.strftime("%Y-%m-%d"),
        generated_at_ist=now_ist.strftime("%d %b %Y, %H:%M IST"),
        data_as_of_ist=now_ist.strftime("%H:%M IST"),
        provider_used=" + ".join(used_set),
        fallback_banner=fallback_banner,
        market_data=market_data,
        top_5=top_5,
        sections=validated_sections,
        what_to_watch=wtw,
        feed_health=feed_health,
    )

    base_url = os.getenv("PAGES_BASE_URL", "https://yuvarajj-git.github.io/NewsUpdateSystem")
    paths = write_outputs(briefing, base_url)
    logger.info("Rendered outputs: %s", {k: str(v) for k, v in paths.items()})

    if not args.dry_run:
        record_published_stories(seen_store, validated_sections, now_ist)
        save_seen_store(seen_store, now_ist)

    return briefing.to_dict()


def run_notify(args: argparse.Namespace, briefing_dict: dict[str, Any] | None = None) -> None:
    if args.wait_until_ist:
        _wait_until_ist(args.wait_until_ist)

    now_ist = datetime.now(IST)
    today_str = now_ist.strftime("%Y-%m-%d")
    seen_store = load_seen_store()

    if not args.force_notify and today_str in seen_store.get("notified_dates", []):
        logger.info("Already notified for %s; skipping (use --force-notify to override).", today_str)
        return

    if briefing_dict is None:
        latest_path = DOCS_DIR / "latest.json"
        if not latest_path.exists():
            raise FileNotFoundError("docs/latest.json not found for --notify-only")
        briefing_dict = json.loads(latest_path.read_text(encoding="utf-8"))

    llm_cfg = load_llm_config()
    base_url = os.getenv("PAGES_BASE_URL", "https://yuvarajj-git.github.io/NewsUpdateSystem")
    sent = send_ntfy(briefing_dict, llm_cfg, base_url)

    index_html = (DOCS_DIR / "index.html").read_text(encoding="utf-8")
    send_email_backup(index_html, f"Daily News Briefing — {briefing_dict['date_ist']}", llm_cfg)

    if sent and not args.dry_run:
        seen_store.setdefault("notified_dates", []).append(today_str)
        save_seen_store(seen_store, now_ist)


def main() -> None:
    parser = argparse.ArgumentParser(description="Automated Daily News Briefing")
    parser.add_argument("--dry-run", action="store_true", help="Offline run using tests/fixtures")
    parser.add_argument("--no-llm", action="store_true", help="Use rules-based fallback only")
    parser.add_argument("--no-notify", "--skip-notify", dest="skip_notify", action="store_true", help="Generate only")
    parser.add_argument("--notify-only", action="store_true", help="Send notification for existing latest.json")
    parser.add_argument("--wait-until-ist", type=str, default=None, help="Sleep until HH:MM IST before sending")
    parser.add_argument("--force-notify", action="store_true", help="Ignore already-notified guard")
    parser.add_argument("--section", type=str, default=None, help="Run a single section (B/C/D/E/F)")
    parser.add_argument("--verify-urls", action="store_true", help="Tolerant HTTP HEAD check on selected URLs")
    args = parser.parse_args()

    briefing_dict: dict[str, Any] | None = None
    if not args.notify_only:
        briefing_dict = run_generation(args)

    if not args.skip_notify and not args.dry_run:
        run_notify(args, briefing_dict)


if __name__ == "__main__":
    main()