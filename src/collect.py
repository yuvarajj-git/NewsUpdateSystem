from __future__ import annotations

import calendar
import logging
import re
from datetime import datetime, timedelta
from html import unescape
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser
import httpx
import trafilatura

from src.config import IST
from src.models import Candidate

logger = logging.getLogger(__name__)

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source",
}


def canonicalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        query = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in TRACKING_PARAMS
        ]
        clean_path = parsed.path.rstrip("/") or "/"
        return urlunparse((
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            clean_path,
            "",
            urlencode(query),
            "",
        ))
    except Exception:
        return url


def clean_html_text(raw: str) -> str:
    text = unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_entry_time(entry: Any, now_ist: datetime) -> datetime:
    struct = entry.get("published_parsed") or entry.get("updated_parsed")
    if struct:
        try:
            ts = calendar.timegm(struct)
            return datetime.fromtimestamp(ts, tz=IST)
        except Exception:
            pass
    return now_ist


def collect_candidates(
    sources_cfg: dict[str, Any],
    now_ist: datetime,
    section_filter: str | None = None,
) -> tuple[list[Candidate], dict[str, Any]]:
    settings = sources_cfg.get("settings", {})
    headers = {"User-Agent": settings.get("user_agent", "NewsUpdateSystem/1.0")}
    timeout = float(settings.get("timeout_seconds", 15))
    max_per_feed = int(settings.get("max_items_per_feed", 25))
    window_hours = int(settings.get("window_hours", 26))
    cutoff_ist = now_ist - timedelta(hours=window_hours)

    feeds = sources_cfg.get("feeds", [])
    if section_filter:
        feeds = [f for f in feeds if f.get("section") == section_filter.upper()]

    candidates: list[Candidate] = []
    health: dict[str, Any] = {"ok": [], "failed": []}
    counter = 1

    with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
        for feed in feeds:
            name = feed["name"]
            url = feed["url"]
            try:
                resp = client.get(url)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.content)
                entries = parsed.entries[:max_per_feed]
                added = 0
                for entry in entries:
                    title = clean_html_text(entry.get("title", ""))
                    link = canonicalize_url(entry.get("link", ""))
                    if not title or not link:
                        continue
                    pub_ist = parse_entry_time(entry, now_ist)
                    if pub_ist < cutoff_ist:
                        continue
                    snippet = clean_html_text(
                        entry.get("summary") or entry.get("description") or ""
                    )
                    candidates.append(
                        Candidate(
                            id=f"c{counter:04d}",
                            title=title,
                            url=link,
                            source=name,
                            section=feed["section"],
                            weight=int(feed.get("weight", 3)),
                            language=feed.get("language", "en"),
                            official=bool(feed.get("official", False)),
                            published_ist=pub_ist.strftime("%d %b %Y, %H:%M IST"),
                            published_ts=pub_ist.timestamp(),
                            snippet=snippet[:600],
                        )
                    )
                    counter += 1
                    added += 1
                health["ok"].append({"name": name, "items": added})
                logger.info("Feed OK: %s (%d recent items)", name, added)
            except Exception as exc:
                health["failed"].append({"name": name, "url": url, "error": str(exc)[:160]})
                logger.warning("Feed failed (skipping): %s -> %s", name, exc)

    return candidates, health


def enrich_top_articles(
    candidates_by_section: dict[str, list[Candidate]],
    sources_cfg: dict[str, Any],
) -> None:
    settings = sources_cfg.get("settings", {})
    top_n = int(settings.get("fetch_article_text_top_n", 5))
    timeout = float(settings.get("article_fetch_timeout", 5))
    headers = {"User-Agent": settings.get("user_agent", "NewsUpdateSystem/1.0")}
    if top_n <= 0:
        return

    with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
        for section, items in candidates_by_section.items():
            for cand in items[:top_n]:
                if cand.article_text:
                    continue
                try:
                    resp = client.get(cand.url)
                    if resp.status_code == 200 and resp.text:
                        extracted = trafilatura.extract(
                            resp.text, include_comments=False, include_tables=False
                        )
                        if extracted:
                            cand.article_text = re.sub(r"\s+", " ", extracted).strip()[:1200]
                except Exception as exc:
                    logger.debug("Article text skip [%s] %s: %s", section, cand.source, exc)