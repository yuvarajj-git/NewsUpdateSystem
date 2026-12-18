from __future__ import annotations

import logging
import os
import smtplib
from datetime import datetime
from email.message import EmailMessage
from typing import Any

import httpx

from src.market import format_market_oneliner

logger = logging.getLogger(__name__)


def _ascii_header(value: str) -> str:
    return (
        value.replace("\u2014", "-")
        .replace("\u2013", "-")
        .encode("ascii", errors="ignore")
        .decode("ascii")
        .strip()
    )


def build_ntfy_message(
    briefing_dict: dict[str, Any], base_url: str, max_bytes: int = 3400
) -> tuple[str, str, str, str]:
    date_ist = briefing_dict["date_ist"]
    try:
        pretty_date = datetime.strptime(date_ist, "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        pretty_date = date_ist

    title = _ascii_header(f"Daily Briefing - {pretty_date}")
    top_5 = briefing_dict.get("top_5", [])
    has_p0 = any(t.get("priority") == "P0" for t in top_5)
    for stories in briefing_dict.get("sections", {}).values():
        if any(s.get("priority") == "P0" for s in stories):
            has_p0 = True

    lines = []
    if briefing_dict.get("fallback_banner"):
        lines.append("[Fallback Mode]")
    for idx, item in enumerate(top_5[:5], start=1):
        lines.append(f"{idx}. [{item['priority']}] {item['headline']}")

    market_line = format_market_oneliner(briefing_dict.get("market_data", {}))
    lines.append("")
    lines.append(f"Markets: {market_line}")
    page_url = f"{base_url.rstrip('/')}/archive/{date_ist}.html"
    lines.append(f"Full briefing: {page_url}")

    body = "\n".join(lines)
    encoded = body.encode("utf-8")
    if len(encoded) > max_bytes:
        body = encoded[: max_bytes - 20].decode("utf-8", errors="ignore") + "\n...Read full link"

    priority = "4" if has_p0 else "3"
    return title, body, priority, _ascii_header(page_url)


def send_ntfy(
    briefing_dict: dict[str, Any],
    llm_cfg: dict[str, Any],
    base_url: str,
) -> bool:
    topic = os.getenv("NTFY_TOPIC", "").strip()
    if not topic:
        logger.warning("NTFY_TOPIC not set; skipping ntfy push.")
        return False

    ncfg = llm_cfg.get("notifications", {})
    server = ncfg.get("ntfy_server", "https://ntfy.sh").rstrip("/")
    max_bytes = int(ncfg.get("ntfy_max_bytes", 3400))
    title, body, priority, page_url = build_ntfy_message(briefing_dict, base_url, max_bytes)

    headers = {
        "Title": title,
        "Priority": priority,
        "Tags": "newspaper,india",
        "Click": page_url,
    }
    url = f"{server}/{topic}"
    with httpx.Client(timeout=20) as client:
        resp = client.post(url, content=body.encode("utf-8"), headers=headers)
        resp.raise_for_status()
        logger.info("Sent main ntfy push (priority=%s)", priority)

        # Optional extra alert per P0 critical story
        p0_stories = [
            s
            for stories in briefing_dict.get("sections", {}).values()
            for s in stories
            if s.get("priority") == "P0"
        ]
        for s in p0_stories[:2]:
            p0_url = _ascii_header(s["links"][0]["url"] if s.get("links") else page_url)
            client.post(
                url,
                content=f"{s['headline']}\n{s['why_it_matters']}".encode("utf-8")[:1500],
                headers={
                    "Title": "CRITICAL P0 ALERT",
                    "Priority": "5",
                    "Tags": "rotating_light",
                    "Click": p0_url or page_url,
                },
            )
    return True


def send_email_backup(html_content: str, subject: str, llm_cfg: dict[str, Any]) -> bool:
    ncfg = llm_cfg.get("notifications", {})
    if not ncfg.get("email_backup_enabled", False):
        return False
    user = os.getenv("GMAIL_USER", "").strip()
    pwd = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    to_addr = os.getenv("EMAIL_TO", user).strip()
    if not (user and pwd and to_addr):
        logger.info("Email backup enabled in config, but GMAIL_USER/GMAIL_APP_PASSWORD missing.")
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to_addr
    msg.set_content("View this briefing in an HTML-capable email client.")
    msg.add_alternative(html_content, subtype="html")

    with smtplib.SMTP(ncfg.get("smtp_host", "smtp.gmail.com"), int(ncfg.get("smtp_port", 587)), timeout=20) as srv:
        srv.starttls()
        srv.login(user, pwd)
        srv.send_message(msg)
    logger.info("Sent email backup to %s", to_addr)
    return True