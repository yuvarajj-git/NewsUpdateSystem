from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import ARCHIVE_DIR, DOCS_DIR, SECTION_NAMES
from src.models import Briefing


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _priority_class(p: str) -> str:
    return {"P0": "p0", "P1": "p1", "P2": "p2", "P3": "p3"}.get(p, "p2")


CSS = """
:root{color-scheme:dark;--bg:#151a1c;--fg:#e6e9e6;--mut:#a3ada8;--glass:rgba(255,255,255,.05);--line:rgba(255,255,255,.09);--pill:#c5d3c6;--ink:#18211c;--sage:#a9c2ae;--up:#9ccfac;--dn:#dfa3a3;--dock:rgba(30,36,38,.9)}
:root[data-theme=light]{color-scheme:light;--bg:#eef0ec;--fg:#26302b;--mut:#58655e;--glass:rgba(255,255,255,.7);--line:rgba(38,48,43,.09);--pill:#3f5949;--ink:#fff;--sage:#44654f;--up:#2f6b46;--dn:#a04650;--dock:rgba(255,255,255,.92)}
*{box-sizing:border-box}html{scroll-padding-block:20px 110px}
body{margin:0;min-height:100vh;color:var(--fg);font:15px/1.6 Manrope,system-ui,sans-serif;overflow-wrap:anywhere;background:radial-gradient(50vmax 50vmax at 5% 0,rgba(120,150,130,.16),transparent 70%),radial-gradient(50vmax 50vmax at 100% 100%,rgba(110,135,155,.14),transparent 70%),var(--bg) fixed}
a{color:inherit;text-decoration:none}p a,li a{color:var(--sage);text-decoration:underline}:focus-visible{outline:2px solid var(--sage);outline-offset:3px}
.wrap{max-width:1180px;margin-inline:auto;padding-inline:max(20px,env(safe-area-inset-left)) max(20px,env(safe-area-inset-right))}
.glass,.card,.mk,.round,.chips a,.dock{background:var(--glass);border:1px solid var(--line);backdrop-filter:blur(22px) saturate(140%);-webkit-backdrop-filter:blur(22px) saturate(140%);box-shadow:inset 0 1px 0 rgba(255,255,255,.09),0 18px 40px rgba(0,0,0,.18)}
header{display:flex;align-items:center;gap:12px;padding-block:calc(20px + env(safe-area-inset-top)) 8px}header div{margin-right:auto}header b{font-size:1.3rem;display:block;line-height:1.2}header small,.small{color:var(--mut);font-size:.8rem}
.round{width:44px;height:44px;border-radius:50%;color:var(--fg);cursor:pointer;font-size:1.1rem}
.chips{display:flex;flex-wrap:wrap;gap:10px;padding-block:14px 22px}
.chips a{flex:1 1 auto;display:flex;align-items:center;justify-content:center;min-height:46px;padding:8px 18px;border-radius:14px;font-weight:600;transition:background .2s}.chips a:hover,.dock a:hover{border-color:var(--sage)}
.chips a[aria-current],.dock a[aria-current]{background:var(--pill);color:var(--ink)}
.js .view{display:none}.js .view.on{display:block;animation:in .25s}@keyframes in{from{opacity:0}}
h1,h2,h3{line-height:1.2;text-wrap:balance;letter-spacing:-.02em}h2{font-size:1.3rem;margin:32px 0 16px}h3{font-size:1.12rem;margin:12px 0 8px}
.hero{position:relative;overflow:hidden;min-height:380px;display:flex;flex-direction:column;justify-content:flex-end;padding:14px;border-radius:28px;border:1px solid var(--line);color:#eef1ee;background:radial-gradient(ellipse at 80% 15%,#8d9a8a,transparent 55%),radial-gradient(ellipse at 10% 25%,#566f62,transparent 60%),radial-gradient(ellipse at 90% 90%,#47606a,transparent 60%),#2a3531}
.hero:before{content:"";position:absolute;width:520px;height:520px;right:-150px;top:-220px;border-radius:50%;border:44px solid rgba(255,255,255,.04)}
.hero>.glass{position:relative;border-radius:22px;padding:clamp(18px,4vw,34px);background:rgba(12,20,16,.48)}.hero h1{font-size:clamp(1.7rem,4.5vw,3rem);margin:10px 0}.hero p{margin:8px 0;max-width:70ch}.hero a.go{display:inline-block;background:#dbe5da;color:#14201a;border-radius:99px;padding:10px 22px;font-weight:800;margin-top:8px}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));align-items:start}
.card,.mk{border-radius:24px;padding:18px}.card p{margin:8px 0}
.num{display:grid;grid-template-columns:52px 1fr;gap:14px}.num>b{width:52px;height:52px;border-radius:18px;background:var(--pill);color:var(--ink);display:grid;place-items:center;font-size:1.3rem}.num h3{margin:4px 0}
.badge,.tag{display:inline-block;font-size:.72rem;font-weight:600;border-radius:99px;padding:2px 10px;margin:0 4px 4px 0;background:var(--glass);border:1px solid var(--line)}
.p0{background:#8f4f57;color:#fff}.p1{background:#85673f;color:#fff}.p2{background:#4a6580;color:#fff}.p3{background:#5a6268;color:#fff}
summary{cursor:pointer;font-weight:800;color:var(--sage);padding:6px 0}
.mkts{grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}.mk b{display:block;font-size:1.7rem;font-weight:600;letter-spacing:-.03em;margin:8px 0 2px;font-variant-numeric:tabular-nums}.up{color:var(--up)}.dn{color:var(--dn)}
.banner{background:#fef3c7;color:#78350f;border-radius:16px;padding:14px;margin-bottom:14px;font-weight:600}
footer{padding-block:40px calc(32px + env(safe-area-inset-bottom))}
.dock{display:none;position:fixed;z-index:5;left:16px;right:16px;bottom:calc(12px + env(safe-area-inset-bottom));border-radius:99px;padding:6px;background:var(--dock)}
.dock a{flex:1;min-height:52px;text-align:center;border-radius:99px;padding:6px 2px;font-size:.72rem;font-weight:600}.dock i{display:block;font-style:normal;font-size:1.15rem}
@media(max-width:760px){.dock{display:flex}footer{padding-bottom:calc(120px + env(safe-area-inset-bottom))}.chips{display:grid;grid-template-columns:1fr 1fr;gap:8px}.chips a:first-child{grid-column:1/-1}.mkts.strip{grid-template-columns:1fr 1fr}}
@media(prefers-reduced-motion:reduce){.js .view.on{animation:none}}
"""

JS = """
var r=document.documentElement;r.classList.add('js');
document.getElementById('theme').onclick=function(){var t=r.dataset.theme==='light'?'dark':'light';r.dataset.theme=t;try{localStorage.setItem('theme',t)}catch(e){}};
function show(){var t=document.getElementById(location.hash.slice(1))||document.getElementById('sec-A'),v=t.closest('.view')||document.getElementById('sec-A');
document.querySelectorAll('.view').forEach(function(x){x.classList.toggle('on',x===v)});
document.querySelectorAll('.chips a,.dock a').forEach(function(a){if(a.hash==='#'+v.id){a.setAttribute('aria-current','page');}else a.removeAttribute('aria-current')});
if(t===v)scrollTo(0,0);else t.scrollIntoView()}
addEventListener('hashchange',show);show();
"""


def _link(url: str, label: str) -> str:
    return f'<a href="{_esc(url)}" target="_blank" rel="noopener noreferrer">{_esc(label)}</a>'


def _badge(p: str) -> str:
    return f'<span class="badge {_priority_class(p)}">{_esc(p)}</span>'


def _section(key: str, title: str, body: str) -> str:
    return f'<section class="view" id="{key}"><h2>{title}</h2>{body}</section>'


def _story(s: Any) -> str:
    tags = "".join(f'<span class="tag">{_esc(t)}</span>' for t in s.tags)
    ev = f'<span class="tag ev">Evidence: {_esc(s.evidence_stage)}</span>' if s.evidence_stage else ""
    corr = '<span class="tag corr">Corroborated (2+ sources)</span>' if s.corroborated else '<span class="tag">Single source</span>'
    links = ", ".join(_link(l["url"], l["source"]) for l in s.links)
    notes = f'<p class="small">Validation note: {_esc("; ".join(s.validation_notes))}</p>' if s.validation_notes else ""
    return f"""<article class="card" id="{_esc(s.story_ref)}">{_badge(s.priority)}{tags}{ev}{corr}
<h3>{_esc(s.headline)}</h3>
<p><strong>Why it matters:</strong> {_esc(s.why_it_matters)}</p>
<details><summary>Full story</summary>
<p><strong>What happened:</strong> {_esc(s.what_happened)}</p>
<p><strong>Impact:</strong> {_esc(s.impact)}</p>
<p class="small">Event: {_esc(s.event_time_ist)}<br>Published: {_esc(s.published_ist)}</p>
{notes}</details><p class="small">Sources: {links}</p></article>"""


def _market(item: dict) -> str:
    price, chg = item.get("price"), item.get("change_pct")
    value = "Unavailable" if price is None else f"{price:,}" if isinstance(price, (int, float)) else price
    cls = "up" if chg and chg > 0 else "dn" if chg and chg < 0 else "small"
    arrow = "▲ " if cls == "up" else "▼ " if cls == "dn" else ""
    change = "Change unavailable" if chg is None else f"{arrow}{chg:+.2f}%"
    return f'<div class="mk">{_esc(item["label"])}<b>{_esc(value)}</b><span class="{cls}">{change}</span><div class="small">As of {_esc(item.get("as_of") or "—")}</div></div>'


def render_html(briefing: Briefing) -> str:
    md = briefing.market_data
    markets = "".join(_market(i) for i in md.get("indicators", {}).values())
    market_block = f'<div class="grid mkts">{markets}</div><p class="small">{_esc(md.get("note", ""))} (Fetched: {_esc(md.get("fetched_at_ist", ""))})</p>'

    top5 = list(briefing.top_5)
    hero = '<p>No Top 5 items generated.</p>'
    if top5:
        t = top5[0]
        hero = f"""<article class="hero"><div class="glass">{_badge(t.priority)}<span class="tag">Top story</span>
<h1><a href="#{_esc(t.story_ref)}">{_esc(t.headline)}</a></h1>
<p><strong>Why it matters:</strong> {_esc(t.why_it_matters)}</p>
<p>Source: {_esc(t.source)}</p><a class="go" href="{_esc(t.primary_url)}" target="_blank" rel="noopener noreferrer">Read the article</a></div></article>"""
    rest = "".join(
        f"""<article class="card num"><b>{i}</b><div>{_badge(t.priority)}
<h3><a href="#{_esc(t.story_ref)}">{_esc(t.headline)}</a></h3>
<p><strong>Why it matters:</strong> {_esc(t.why_it_matters)}</p>
<p class="small">Source: {_link(t.primary_url, t.source)}</p></div></article>"""
        for i, t in enumerate(top5[1:], start=2)
    )
    home = f'{hero}<h2>Markets</h2><div class="grid mkts strip">{markets}</div><h2>More you must know</h2><div class="grid">{rest}</div>'
    parts = [f'<section class="view" id="sec-A">{home}</section>']
    for key in ("B", "C", "D", "E", "F"):
        stories = briefing.sections.get(key, [])
        body = "".join(map(_story, stories)) or "<p>No qualifying stories met editorial thresholds today.</p>"
        body = f'<div class="grid">{body}</div>'
        if key == "E":
            body = f'<div id="markets">{market_block}</div>{body}'
        parts.append(_section(f"sec-{key}", f"{_esc(SECTION_NAMES[key])} ({len(stories)})", body))

    wtw = briefing.what_to_watch

    def items(values: list, empty: str) -> str:
        return "<ul>" + "".join(f"<li>{_esc(v)}</li>" for v in values or [empty]) + "</ul>"

    watch = f"""<div class="grid"><div class="card"><h3>Market watch</h3><p>{_esc(wtw.market_watch)}</p></div>
<div class="card"><h3>Key developments</h3>{items(wtw.developments, "None flagged.")}</div>
<div class="card"><h3>Scheduled events (next 48h)</h3>{items(wtw.scheduled_events, "No scheduled calendar events in next 48h.")}</div>
<div class="card"><h3>Needs verification</h3>{items(wtw.uncertainties, "None flagged.")}</div></div>"""
    parts.append(_section("sec-G", "What to watch today", watch))

    try:
        day = datetime.strptime(briefing.date_ist, "%Y-%m-%d").strftime("%A, %d %B %Y")
    except ValueError:
        day = briefing.date_ist
    banner = f'<div class="banner">{_esc(briefing.fallback_banner)}</div>' if briefing.fallback_banner else ""
    status = "Fallback edition" if briefing.fallback_banner else "Published"
    chips = "".join(
        f'<a href="#sec-{k}">{label}</a>'
        for k, label in zip("ABCDEFG", ("Today", "World", "India", "Tamil Nadu", "Finance", "Science & more", "Watch"))
    )
    dock = "".join(
        f'<a href="#sec-{k}"><i aria-hidden="true">{icon}</i>{label}</a>'
        for k, icon, label in (("A", "⌂", "Today"), ("B", "◎", "World"), ("D", "⌖", "Tamil Nadu"), ("E", "₹", "Finance"), ("G", "◷", "Watch"))
    )

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Daily News Briefing — {_esc(briefing.date_ist)}</title>
<script>try{{document.documentElement.dataset.theme=localStorage.getItem('theme')||'dark'}}catch(e){{}}</script>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;600;800&display=swap">
<style>{CSS}</style>
</head>
<body>
<header class="wrap"><div><b>NewsUpdate</b><small>{_esc(day)}</small></div>
<button class="round" id="theme" aria-label="Switch light or dark theme">◐</button></header>
<nav class="chips wrap" aria-label="Sections">{chips}</nav>
<main class="wrap">{banner}{"".join(parts)}</main>
<footer class="wrap small">{status}. Data as of {_esc(briefing.data_as_of_ist)}. Generated {_esc(briefing.generated_at_ist)}. Engine: {_esc(briefing.provider_used)}. <a href="feed.xml">Atom feed</a></footer>
<nav class="dock" aria-label="Quick sections">{dock}</nav>
<script>{JS}</script>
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