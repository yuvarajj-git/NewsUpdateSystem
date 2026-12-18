from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import yfinance as yf

logger = logging.getLogger(__name__)

TICKERS: list[tuple[str, str, str | None]] = [
    ("nifty_50", "NIFTY 50", "^NSEI"),
    ("sensex", "SENSEX", "^BSESN"),
    ("bank_nifty", "Bank Nifty", "^NSEBANK"),
    ("usd_inr", "USD/INR", "INR=X"),
    ("brent_crude", "Brent Crude (USD/bbl)", "BZ=F"),
    ("gold", "Gold (USD/oz)", "GC=F"),
    ("sp_500", "S&P 500", "^GSPC"),
    ("nasdaq", "Nasdaq Composite", "^IXIC"),
    ("nikkei_225", "Nikkei 225", "^N255"),
    ("hang_seng", "Hang Seng", "^HSI"),
    ("us_10y_yield", "US 10Y Yield (%)", "^TNX"),
    ("india_10y_yield", "India 10Y Yield (%)", None),
]


def _fetch_one(symbol: str) -> dict[str, Any] | None:
    hist = yf.Ticker(symbol).history(period="5d", interval="1d")
    if hist is None or hist.empty:
        return None
    closes = hist["Close"].dropna()
    if closes.empty:
        return None
    last_val = float(closes.iloc[-1])
    prev_val = float(closes.iloc[-2]) if len(closes) >= 2 else None
    pct = ((last_val - prev_val) / prev_val * 100.0) if (prev_val and prev_val != 0) else None
    last_date = str(closes.index[-1].date())
    return {
        "price": round(last_val, 2),
        "change_pct": round(pct, 2) if pct is not None else None,
        "as_of": last_date,
    }


def fetch_market_data(now_ist: datetime) -> dict[str, Any]:
    results: dict[str, Any] = {
        "fetched_at_ist": now_ist.strftime("%d %b %Y, %H:%M IST"),
        "note": "Indian indices reflect previous market close; missing feeds remain unavailable (null).",
        "indicators": {},
    }
    for key, label, symbol in TICKERS:
        if not symbol:
            results["indicators"][key] = {
                "label": label,
                "price": None,
                "change_pct": None,
                "as_of": None,
                "status": "unavailable",
            }
            continue
        try:
            data = _fetch_one(symbol)
            if data is None:
                results["indicators"][key] = {
                    "label": label,
                    "price": None,
                    "change_pct": None,
                    "as_of": None,
                    "status": "unavailable",
                }
            else:
                results["indicators"][key] = {
                    "label": label,
                    **data,
                    "status": "ok",
                }
        except Exception as exc:
            logger.warning("Market fetch failed for %s (%s): %s", label, symbol, exc)
            results["indicators"][key] = {
                "label": label,
                "price": None,
                "change_pct": None,
                "as_of": None,
                "status": "unavailable",
            }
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