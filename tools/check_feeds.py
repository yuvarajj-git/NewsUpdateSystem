"""Verify every RSS/Atom feed in config/sources.yaml and print a health report."""
from __future__ import annotations

import sys
from pathlib import Path

import feedparser
import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
cfg = yaml.safe_load((ROOT / "config" / "sources.yaml").read_text(encoding="utf-8"))
headers = {"User-Agent": cfg.get("settings", {}).get("user_agent", "NewsUpdateSystem/1.0")}
timeout = float(cfg.get("settings", {}).get("timeout_seconds", 15))

ok_count = 0
fail_count = 0

with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
    for feed in cfg.get("feeds", []):
        name = feed["name"]
        url = feed["url"]
        try:
            r = client.get(url)
            r.raise_for_status()
            parsed = feedparser.parse(r.content)
            count = len(parsed.entries)
            status = "OK" if count > 0 else "EMPTY"
            print(f"[{status:5}] {feed['section']} | {name:30} | items={count:3} | {url}")
            ok_count += 1
        except Exception as exc:
            print(f"[FAIL ] {feed['section']} | {name:30} | {exc} | {url}")
            fail_count += 1

print(f"\nSummary: {ok_count} reachable, {fail_count} failed.")
sys.exit(0 if ok_count > 0 else 1)