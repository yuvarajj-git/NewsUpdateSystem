from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from src.config import ARCHIVE_DIR, DOCS_DIR, SECTION_NAMES
from src.models import Briefing


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _priority_class(p: str) -> str:
    return {"P0": "p0", "P1": "p1", "P2": "p2", "P3": "p3"}.get(p, "p2")


def render_html(briefing: Briefing) -> str:
    ind = briefing.market_data.get("indicators", {})
    market_rows = []
    for item in ind.values():
        price = "unavailable" if item.get("price") is None else f"{item['price']}"
        chg = item.get("change_pct")
        chg_str = f"{chg:+.2f}%" if chg is not None else "—"
        as_of = item.get("as_of") or "—"
        market_rows.append(
            f"<tr><td>{_esc(item['label'])}</td><td>{_esc(price)}</td><td>{_esc(chg_str)}</td><td>{_esc(as_of)}</td></tr>"
        )

    top5_html = []
    for idx, t in enumerate(briefing.top_5, start=1):
        top5_html.append(
            f"""<li class="top-item">
              <span class="badge {_priority_class(t.priority)}">{_esc(t.priority)}</span>
              <strong>#{idx}. <a href="#{_esc(t.story_ref)}">{_esc(t.headline)}</a></strong>
              <p>{_esc(t.why_it_matters)}
              <a class="ext" href="{_esc(t.primary_url)}" target="_blank" rel="noopener noreferrer">[{_esc(t.source)}]</a></p>
            </li>"""
        )

    sections_html = []
    for sec_key in ("B", "C", "D", "E", "F"):
        stories = briefing.sections.get(sec_key, [])
        sec_title = SECTION_NAMES[sec_key]
        cards = []
        for s in stories:
            tags_html = "".join(f'<span class="tag">{_esc(tag)}</span>' for tag in s.tags)
            ev_html = f'<span class="tag ev">Evidence: {_esc(s.evidence_stage)}</span>' if s.evidence_stage else ""
            corr_html = '<span class="tag corr">Corroborated (2+ sources)</span>' if s.corroborated else '<span class="tag single">Single source</span>'
            links_html = " · ".join(
                f'<a href="{_esc(l["url"])}" target="_blank" rel="noopener noreferrer">{_esc(l["source"])} ↗</a>'
                for l in s.links
            )
            notes_html = (
                f'<p class="notes">Validation note: {_esc("; ".join(s.validation_notes))}</p>'
                if s.validation_notes
                else ""
            )
            cards.append(
                f"""<article class="card" id="{_esc(s.story_ref)}">
                  <div class="meta">
                    <span class="badge {_priority_class(s.priority)}">{_esc(s.priority)}</span>
                    {tags_html}{ev_html}{corr_html}
                  </div>
                  <h3>{_esc(s.headline)}</h3>
                  <p><strong>What happened:</strong> {_esc(s.what_happened)}</p>
                  <p><strong>Why it matters:</strong> {_esc(s.why_it_matters)}</p>
                  <p><strong>Impact:</strong> {_esc(s.impact)}</p>
                  <p class="times">Event: {_esc(s.event_time_ist)} · Published: {_esc(s.published_ist)}</p>
                  <p class="sources">Sources: {links_html}</p>
                  {notes_html}
                </article>"""
            )
        body = "\n".join(cards) if cards else "<p class='empty'>No qualifying stories met editorial thresholds today.</p>"
        sections_html.append(
            f"""<details open id="sec-{sec_key}">
              <summary>{sec_key}. {_esc(sec_title)} ({len(stories)})</summary>
              <div class="section-body">{body}</div>
            </details>"""
        )

    wtw = briefing.what_to_watch
    banner = f'<div class="banner">{_esc(briefing.fallback_banner)}</div>' if briefing.fallback_banner else ""
    devs_li = "".join(f"<li>{_esc(d)}</li>" for d in wtw.developments) or "<li>None flagged.</li>"
    sched_li = "".join(f"<li>{_esc(e)}</li>" for e in wtw.scheduled_events) or "<li>No scheduled calendar events in next 48h.</li>"
    unc_li = "".join(f"<li>{_esc(u)}</li>" for u in wtw.uncertainties) or "<li>None flagged.</li>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Daily News Briefing — {_esc(briefing.date_ist)}</title>
<style>
  :root {{ color-scheme: light dark; --bg:#ffffff; --fg:#18181b; --muted:#52525b; --card:#f4f4f5; --border:#d4d4d8; --link:#1d4ed8; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg:#09090b; --fg:#f4f4f5; --muted:#a1a1aa; --card:#18181b; --border:#27272a; --link:#60a5fa; }}
  }}
  body {{ font-family: system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--fg); margin:0; padding:1rem; line-height:1.55; max-width:900px; margin-inline:auto; }}
  a {{ color:var(--link); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
  header {{ border-bottom:1px solid var(--border); padding-bottom:.75rem; margin-bottom:1rem; }}
  h1 {{ font-size:1.45rem; margin:0 0 .25rem; }}
  .sub {{ font-size:.88rem; color:var(--muted); margin:0; }}
  nav.jump {{ display:flex; flex-wrap:wrap; gap:.4rem; margin:.75rem 0 1rem; }}
  nav.jump a {{ background:var(--card); border:1px solid var(--border); padding:.25rem .6rem; border-radius:999px; font-size:.82rem; }}
  .banner {{ background:#fef3c7; color:#78350f; border:1px solid #f59e0b; padding:.75rem; border-radius:.5rem; margin-bottom:1rem; font-weight:600; }}
  .badge {{ display:inline-block; font-size:.74rem; font-weight:700; padding:.12rem .45rem; border-radius:.3rem; color:#fff; margin-right:.25rem; }}
  .p0 {{ background:#dc2626; }} .p1 {{ background:#ea580c; }} .p2 {{ background:#2563eb; }} .p3 {{ background:#52525b; }}
  .tag {{ display:inline-block; font-size:.72rem; border:1px solid var(--border); padding:.08rem .4rem; border-radius:.3rem; margin-right:.25rem; color:var(--muted); }}
  .corr {{ border-color:#16a34a; color:#16a34a; }} .ev {{ border-color:#9333ea; color:#9333ea; }}
  details {{ border:1px solid var(--border); border-radius:.6rem; margin-bottom:1rem; padding:.5rem .8rem; }}
  summary {{ font-weight:700; font-size:1.08rem; cursor:pointer; padding:.25rem 0; }}
  .card {{ background:var(--card); border-radius:.5rem; padding:.85rem; margin:.7rem 0; }}
  .card h3 {{ margin:.35rem 0 .45rem; font-size:1.05rem; }}
  .card p {{ margin:.3rem 0; font-size:.94rem; }}
  .times, .sources, .notes {{ font-size:.82rem; color:var(--muted); }}
  .notes {{ color:#d97706; }}
  table {{ width:100%; border-collapse:collapse; font-size:.88rem; margin:.5rem 0; }}
  th, td {{ text-align:left; border-bottom:1px solid var(--border); padding:.35rem .4rem; }}
  ol.top5 {{ padding-left:1.1rem; }}
  .top-item {{ margin-bottom:.65rem; }}
</style>
</head>
<body>
<header>
  <h1>Daily News Briefing — {_esc(briefing.date_ist)}</h1>
  <p class="sub">Data as of {_esc(briefing.data_as_of_ist)} · Generated: {_esc(briefing.generated_at_ist)} · Engine: {_esc(briefing.provider_used)} · <a href="feed.xml">Atom Feed</a></p>
  <nav class="jump">
    <a href="#sec-A">A. Top 5</a>
    <a href="#sec-B">B. World</a>
    <a href="#sec-C">C. India</a>
    <a href="#sec-D">D. Tamil Nadu</a>
    <a href="#sec-E">E. Finance</a>
    <a href="#sec-F">F. Science/Tech/Sports</a>
    <a href="#sec-G">G. Watch Today</a>
    <a href="#markets">Markets</a>
  </nav>
</header>
{banner}
<details open id="sec-A">
  <summary>A. Top 5 — Must Know</summary>
  <ol class="top5">{"".join(top5_html) or "<li>No Top 5 items generated.</li>"}</ol>
</details>

{"".join(sections_html)}

<details open id="sec-G">
  <summary>G. What to Watch Today</summary>
  <div class="section-body">
    <p><strong>Market Watch:</strong> {_esc(wtw.market_watch)}</p>
    <p><strong>Key Developments:</strong></p><ul>{devs_li}</ul>
    <p><strong>Scheduled Events (Next 48h):</strong></p><ul>{sched_li}</ul>
    <p><strong>Uncertainties / Needs Verification:</strong></p><ul>{unc_li}</ul>
  </div>
</details>

<details open id="markets">
  <summary>Fetched Market Snapshot</summary>
  <p class="sub">{_esc(briefing.market_data.get("note", ""))} (Fetched: {_esc(briefing.market_data.get("fetched_at_ist", ""))})</p>
  <table>
    <thead><tr><th>Indicator</th><th>Last Close / Price</th><th>1D Change</th><th>As Of</th></tr></thead>
    <tbody>{"".join(market_rows)}</tbody>
  </table>
</details>
</body>
</html>
"""


def render_atom(briefing: Briefing, base_url: str) -> str:
    page_url = f"{base_url.rstrip('/')}/archive/{briefing.date_ist}.html"
    entries = []
    for t in briefing.top_5:
        entries.append(
            f"""  <entry>
    <title>[{_esc(t.priority)}] {_esc(t.headline)}</title>
    <link href="{_esc(t.primary_url)}"/>
    <id>{_esc(page_url)}#{_esc(t.story_ref)}</id>
    <updated>{_esc(briefing.date_ist)}T01:30:00Z</updated>
    <summary>{_esc(t.why_it_matters)}</summary>
  </entry>"""
        )
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Daily News Briefing</title>
  <link href="{_esc(base_url.rstrip('/'))}/"/>
  <updated>{_esc(briefing.date_ist)}T01:30:00Z</updated>
  <id>{_esc(base_url.rstrip('/'))}/feed.xml</id>
{chr(10).join(entries)}
</feed>
"""


def write_outputs(briefing: Briefing, base_url: str) -> dict[str, Path]:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    html_content = render_html(briefing)
    index_path = DOCS_DIR / "index.html"
    archive_path = ARCHIVE_DIR / f"{briefing.date_ist}.html"
    latest_json_path = DOCS_DIR / "latest.json"
    atom_path = DOCS_DIR / "feed.xml"

    index_path.write_text(html_content, encoding="utf-8")
    archive_path.write_text(html_content, encoding="utf-8")
    latest_json_path.write_text(
        json.dumps(briefing.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    atom_path.write_text(render_atom(briefing, base_url), encoding="utf-8")
    return {
        "index": index_path,
        "archive": archive_path,
        "latest_json": latest_json_path,
        "atom": atom_path,
    }