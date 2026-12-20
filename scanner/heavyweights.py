"""Heavyweights card for the #general morning post.

What the biggest stocks in the Nikkei 225 and Nasdaq 100 did in their last session, so you can
see whether the index move was carried by its heavyweights or by the rest of the market.

  * Nikkei: the Nikkei is price-weighted, so a few high-priced stocks carry a big share of it.
    Each stock's contribution in index points = weight x prior index close x the stock's % move.
    Weights come from heavyweights.json (Nikkei monthly factsheet), so the points are close
    estimates, shown with "≈".
  * Chips overnight: the Philadelphia Semiconductor index. Advantest and Tokyo Electron are
    chip-equipment names, so the card flags a big US chip move ahead of the Tokyo open.
  * Nasdaq: % move of the top 8 names and how many were up.
  * Earnings in the next 7 days for any of these names (from scanner.earnings).

Prices: Yahoo Finance's keyless chart endpoint, daily bars. If it can't be reached the card
says so and the rest of the morning post carries on."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp

log = logging.getLogger("scanner.heavyweights")

ENABLED = (os.getenv("HEAVYWEIGHTS", "on") or "on").lower() not in ("0", "off", "false", "no")
FILE = Path(os.getenv("HEAVYWEIGHTS_FILE", str(Path(__file__).resolve().parent.parent / "heavyweights.json")))
CHART_URLS = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{s}",
    "https://query2.finance.yahoo.com/v8/finance/chart/{s}",
)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/126.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}
BIG_CHIP_MOVE = 1.5          # % move in the chip index worth flagging before the Tokyo open
COLOUR = 0x6B4E9B


def load(path: Path = FILE) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.warning("heavyweights.json unreadable: %s", e)
        return {}


def parse_chart(payload: dict) -> dict | None:
    """Last completed daily close vs the one before: {'close', 'prev', 'pct', 'date'}."""
    try:
        res = payload["chart"]["result"][0]
        ts = res.get("timestamp") or []
        closes = res["indicators"]["quote"][0]["close"]
        tz = ZoneInfo(res.get("meta", {}).get("exchangeTimezoneName") or "UTC")
    except (KeyError, IndexError, TypeError):
        return None
    pts = [(t, c) for t, c in zip(ts, closes) if c is not None]
    if len(pts) < 2:
        return None
    (_, prev), (t, close) = pts[-2], pts[-1]
    if not prev:
        return None
    return {"close": close, "prev": prev, "pct": (close / prev - 1) * 100,
            "date": datetime.fromtimestamp(t, tz).date().isoformat()}


async def quote(http: aiohttp.ClientSession, sym: str) -> dict | None:
    for url in CHART_URLS:
        try:
            async with http.get(url.format(s=sym), params={"range": "5d", "interval": "1d"}, headers=HEADERS,
                                timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    log.warning("Quote %s: HTTP %s from %s", sym, r.status, url.split("/")[2])
                    continue
                q = parse_chart(await r.json(content_type=None))
                if q:
                    return q
        except Exception as e:  # noqa: BLE001
            log.warning("Quote %s failed: %s", sym, e)
    return None


async def fetch(http: aiohttp.ClientSession, cfg: dict) -> dict[str, dict]:
    syms = {s["quote"] for grp in ("nikkei", "nasdaq") for s in cfg.get(grp, {}).get("stocks", [])}
    syms |= {cfg.get(g, {}).get("index") for g in ("nikkei", "nasdaq")} | {cfg.get("chips_index")}
    syms.discard(None)
    got = await asyncio.gather(*(quote(http, s) for s in sorted(syms)))
    return {s: q for s, q in zip(sorted(syms), got) if q}


def _pct(p: float) -> str:
    return f"{p:+.1f}%"


def nikkei_lines(cfg: dict, q: dict[str, dict]) -> list[str]:
    nk = cfg.get("nikkei", {})
    idx = q.get(nk.get("index", ""))
    rows, total = [], 0.0
    for s in nk.get("stocks", []):
        sq = q.get(s["quote"])
        if not sq:
            rows.append(f"{s['name']}: no price")
            continue
        pts = s["weight"] / 100 * idx["prev"] * sq["pct"] / 100 if idx else None
        if pts is not None:
            total += pts
        rows.append(f"{s['name']} {_pct(sq['pct'])}" + (f" → ≈{pts:+,.0f} pts" if pts is not None else ""))
    if not rows:
        return []
    weight = sum(s["weight"] for s in nk.get("stocks", []))
    head = f"**Nikkei** (top {len(nk['stocks'])} ≈ {weight:.0f}% of the index)"
    if idx:
        head += f" · index {_pct(idx['pct'])} ({idx['close'] - idx['prev']:+,.0f} pts) on {idx['date']}"
    out = [head, " · ".join(rows)]
    if idx:
        move = idx["close"] - idx["prev"]
        if abs(move) < 1:
            out.append("Read: index flat.")
        elif total * move < 0:
            out.append(f"Read: heavyweights {total:+,.0f} pts against an index move of {move:+,.0f}: "
                       "the rest of the market drove it, a broader move than it looks.")
        else:
            share = min(abs(total / move), 9.99)
            out.append(f"Read: heavyweights ≈{total:+,.0f} pts = {share:.0%} of the move" +
                       (": narrow, a few stocks carried it." if share >= 0.6 else ": broad move, not just the heavyweights."))
    return out


def chips_line(cfg: dict, q: dict[str, dict]) -> str | None:
    sox = q.get(cfg.get("chips_index", ""))
    if not sox:
        return None
    names = [s["name"] for s in cfg.get("nikkei", {}).get("stocks", []) if s.get("chips")]
    w = sum(s["weight"] for s in cfg.get("nikkei", {}).get("stocks", []) if s.get("chips"))
    line = f"**US chips overnight** (SOX) {_pct(sox['pct'])}"
    if abs(sox["pct"]) >= BIG_CHIP_MOVE and names:
        way = "up" if sox["pct"] > 0 else "down"
        line += (f": big move {way}. {' and '.join(names)} (≈{w:.0f}% of the Nikkei) are chip-equipment names; "
                 f"watch whether they open {way} with it at 9am Tokyo.")
    return line


def nasdaq_lines(cfg: dict, q: dict[str, dict]) -> list[str]:
    nd = cfg.get("nasdaq", {})
    got = [(s, q[s["quote"]]) for s in nd.get("stocks", []) if s["quote"] in q]
    if not got:
        return []
    idx = q.get(nd.get("index", ""))
    up = sum(1 for _, sq in got if sq["pct"] > 0)
    head = f"**Nasdaq top {len(got)}** · {up} of {len(got)} up"
    if idx:
        head += f" · NDX {_pct(idx['pct'])} on {idx['date']}"
    rows = " · ".join(f"{s['symbol']} {_pct(sq['pct'])}" for s, sq in sorted(got, key=lambda x: -abs(x[1]["pct"])))
    out = [head, rows]
    if idx:
        avg = sum(sq["pct"] for _, sq in got) / len(got)
        if avg * idx["pct"] < 0:
            out.append(f"Read: megacaps averaged {_pct(avg)} against the index's {_pct(idx['pct'])}: "
                       "the rest of the index drove it.")
        elif up in (0, len(got)):
            out.append(f"Read: all {len(got)} moved the same way: megacaps carried the index.")
    return out


def earnings_line(cfg: dict, evs: list[dict], now: datetime) -> str | None:
    syms = {s["symbol"] for g in ("nikkei", "nasdaq") for s in cfg.get(g, {}).get("stocks", [])}
    names = {s["symbol"]: s["name"] for g in ("nikkei", "nasdaq") for s in cfg.get(g, {}).get("stocks", [])}
    soon = [e for e in evs if e.get("symbol") in syms and 0 <= (e["t"] - now).total_seconds() <= 7 * 86400]
    if not soon:
        return "📅 **Earnings next 7 days:** none of these names."
    syd = ZoneInfo("Australia/Sydney")
    return "📅 **Earnings next 7 days:** " + " · ".join(
        f"{names.get(e['symbol'], e['symbol'])} {e['t'].astimezone(syd):%a %-d %b} ({e.get('when', '')})" for e in soon[:6])


def build_card(cfg: dict, q: dict[str, dict], evs: list[dict], now: datetime) -> dict:
    lines = nikkei_lines(cfg, q) if q else []
    c = chips_line(cfg, q)
    if c:
        lines.append(c)
    nd = nasdaq_lines(cfg, q)
    if nd:
        lines += [""] + nd
    if not lines:
        lines = ["Couldn't get stock prices this morning (Yahoo Finance unreachable)."]
    e = earnings_line(cfg, evs, now)
    if e:
        lines += ["", e]
    return {"title": "🏋️ Heavyweights · last session", "color": COLOUR, "description": "\n".join(lines)[:1500],
            "footer": {"text": f"Nikkei points ≈ weight × index × % move · weights: {cfg.get('nikkei', {}).get('weights_asof', '?')}"}}


async def card(http: aiohttp.ClientSession, now: datetime | None = None) -> dict | None:
    if not ENABLED:
        return None
    now = now or datetime.now(timezone.utc)
    cfg = load()
    if not cfg:
        return None
    try:
        q = await fetch(http, cfg)
    except Exception:  # noqa: BLE001
        log.exception("Heavyweights fetch failed")
        q = {}
    try:
        from . import earnings
        evs = await earnings.upcoming(http, now)
    except Exception:  # noqa: BLE001
        log.exception("Heavyweights: earnings lookup failed")
        evs = []
    return build_card(cfg, q, evs, now)
