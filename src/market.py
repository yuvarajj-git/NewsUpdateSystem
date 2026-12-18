from __future__ import annotations

import csv
import io
import logging
import time
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx
import yfinance as yf

from src.config import IST

logger = logging.getLogger(__name__)

# (key, label, yahoo_symbol, stooq_symbol)
TICKERS: list[tuple[str, str, str | None, str | None]] = [
    ("nifty_50", "NIFTY 50", "^NSEI", None),
    ("sensex", "SENSEX", "^BSESN", None),
    ("bank_nifty", "Bank Nifty", "^NSEBANK", None),
    ("usd_inr", "USD/INR", "INR=X", "usdinr"),
    ("brent_crude", "Brent Crude (USD/bbl)", "BZ=F", None),
    ("gold", "Gold (USD/oz)", "GC=F", "xauusd"),
    ("sp_500", "S&P 500", "^GSPC", "^spx"),
    ("nasdaq", "Nasdaq Composite", "^IXIC", "^ndq"),
    ("nikkei_225", "Nikkei 225", "^N255", "^nkx"),
    ("hang_seng", "Hang Seng", "^HSI", "^hsi"),
    ("us_10y_yield", "US 10Y Yield (%)", "^TNX", None),
    ("india_10y_yield", "India 10Y Yield (%)", None, None),
]

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}


def _fetch_yahoo_chart(client: httpx.Client, symbol: str) -> dict[str, Any] | None:
    enc = quote(symbol, safe="")
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/{enc}?range=5d&interval=1d"
        try:
            resp = client.get(url)
            if resp.status_code == 429:
                time.sleep(1.5)
                continue
            resp.raise_for_status()
            payload = resp.json()
            result = (payload.get("chart") or {}).get("result") or []
            if not result:
                continue
            timestamps = result[0].get("timestamp") or []
            closes_raw = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
            points = [
                (ts, float(c))
                for ts, c in zip(timestamps, closes_raw)
                if ts is not None and c is not None
            ]
            if not points:
                continue
            last_ts, last_val = points[-1]
            prev_val = points[-2][1] if len(points) >= 2 else (result[0].get("meta") or {}).get("chartPreviousClose")
            pct = ((last_val - float(prev_val)) / float(prev_val) * 100.0) if prev_val else None
            as_of = datetime.fromtimestamp(last_ts, tz=IST).strftime("%Y-%m-%d")
            return {
                "price": round(last_val, 2),
                "change_pct": round(pct, 2) if pct is not None else None,
                "as_of": as_of,
            }
        except Exception:
            continue
    return None


def _fetch_stooq(client: httpx.Client, stooq_symbol: str) -> dict[str, Any] | None:
    url = f"https://stooq.com/q/d/l/?s={quote(stooq_symbol, safe='')}&i=d"
    resp = client.get(url)
    resp.raise_for_status()
    rows = list(csv.DictReader(io.StringIO(resp.text)))
    valid = [r for r in rows if r.get("Close") and r.get("Date")]
    if not valid:
        return None
    last_row = valid[-1]
    last_val = float(last_row["Close"])
    prev_val = float(valid[-2]["Close"]) if len(valid) >= 2 else None
    pct = ((last_val - prev_val) / prev_val * 100.0) if prev_val else None
    return {
        "price": round(last_val, 2),
        "change_pct": round(pct, 2) if pct is not None else None,
        "as_of": last_row["Date"],
    }


def _fetch_frankfurter_usdinr(client: httpx.Client, now_ist: datetime) -> dict[str, Any] | None:
    start = (now_ist - timedelta(days=7)).strftime("%Y-%m-%d")
    end = now_ist.strftime("%Y-%m-%d")
    url = f"https://api.frankfurter.app/{start}..{end}?from=USD&to=INR"
    resp = client.get(url)
    resp.raise_for_status()
    rates = resp.json().get("rates") or {}
    dates = sorted(rates.keys())
    if not dates:
        return None
    last_d = dates[-1]
    last_val = float(rates[last_d]["INR"])
    prev_val = float(rates[dates[-2]]["INR"]) if len(dates) >= 2 else None
    pct = ((last_val - prev_val) / prev_val * 100.0) if prev_val else None
    return {
        "price": round(last_val, 2),
        "change_pct": round(pct, 2) if pct is not None else None,
        "as_of": last_d,
    }


def _fetch_yfinance_fallback(symbol: str) -> dict[str, Any] | None:
    hist = yf.Ticker(symbol).history(period="5d", interval="1d")
    if hist is None or hist.empty:
        return None
    closes = hist["Close"].dropna()
    if closes.empty:
        return None
    last_val = float(closes.iloc[-1])
    prev_val = float(closes.iloc[-2]) if len(closes) >= 2 else None
    pct = ((last_val - prev_val) / prev_val * 100.0) if prev_val else None
    return {
        "price": round(last_val, 2),
        "change_pct": round(pct, 2) if pct is not None else None,
        "as_of": str(closes.index[-1].date()),
    }


def fetch_market_data(now_ist: datetime) -> dict[str, Any]:
    results: dict[str, Any] = {
        "fetched_at_ist": now_ist.strftime("%d %b %Y, %H:%M IST"),
        "note": "Indian indices reflect previous market close; missing feeds remain unavailable (null).",
        "indicators": {},
    }

    with httpx.Client(headers=BROWSER_HEADERS, timeout=12, follow_redirects=True) as client:
        for key, label, yahoo_sym, stooq_sym in TICKERS:
            if not yahoo_sym and not stooq_sym:
                results["indicators"][key] = {
                    "label": label, "price": None, "change_pct": None, "as_of": None, "status": "unavailable"
                }
                continue

            data: dict[str, Any] | None = None
            try:
                if yahoo_sym:
                    data = _fetch_yahoo_chart(client, yahoo_sym)
                    time.sleep(0.7)
                if data is None and key == "usd_inr":
                    data = _fetch_frankfurter_usdinr(client, now_ist)
                if data is None and stooq_sym:
                    data = _fetch_stooq(client, stooq_sym)
                if data is None and yahoo_sym:
                    data = _fetch_yfinance_fallback(yahoo_sym)
            except Exception as exc:
                logger.warning("Market fetch failed for %s: %s", label, exc)

            if data is None:
                results["indicators"][key] = {
                    "label": label, "price": None, "change_pct": None, "as_of": None, "status": "unavailable"
                }
            else:
                results["indicators"][key] = {"label": label, **data, "status": "ok"}

    return results


def format_market_oneliner(market_data: dict[str, Any]) -> str:
    ind = market_data.get("indicators", {})
    parts: list[str] = []
    for key, short in [("nifty_50", "NIFTY"), ("sensex", "SENSEX"), ("usd_inr", "USD/INR"), ("brent_crude", "Brent")]:
        item = ind.get(key, {})
        if item.get("price") is not None:
            chg = item.get("change_pct")
            chg_str = f" ({chg:+.2f}%)" if chg is not None else ""
            parts.append(f"{short} {item['price']}{chg_str}")
        else:
            parts.append(f"{short} unavailable")
    return " | ".join(parts)