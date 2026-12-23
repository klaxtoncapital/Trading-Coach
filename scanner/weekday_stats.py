"""What today's weekday typically does on the Nikkei: a few lines for the NKD card.

The numbers live in weekday_stats.json and come from Dave's TradingView dashboard "Tokyo Weekday
Stats [Klaxton]". They are a snapshot, not live: after STALE_DAYS the lines say they need a refresh."""
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger("scanner.weekday_stats")

FILE = Path(__file__).resolve().parent.parent / "weekday_stats.json"
TOKYO = ZoneInfo("Asia/Tokyo")
STALE_DAYS = 45
NAMES = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays")


def _way(up: int) -> str:
    return f"up {up}%" if up >= 50 else f"down {100 - up}%"


def lines(now: datetime, path: Path = FILE) -> list[str]:
    """Lines for today's Tokyo weekday; [] at weekends or if the file can't be used."""
    today = now.astimezone(TOKYO).date()
    if today.weekday() > 4:
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        s = data["days"][str(today.weekday())]
        lean = "a real lean" if s["lean"] else "no real lean, don't use as bias"
        out = [
            f"🗓️ **{NAMES[today.weekday()]} in Tokyo** ({s['n']} since {data['since']})",
            f"Range {s['range_3m']} ticks last 3 months, {s['range_2y']} over 2 years "
            f"(Tokyo {s['tokyo']} · London {s['london']} · NY {s['ny']})",
            f"Closes: full day {_way(s['day_up'])} ({lean}) · Tokyo session {_way(s['tokyo_up'])}",
            f"25+ ticks both sides of the 8:45 open {s['both25']}% · followed last Nasdaq session {s['followed']}%",
        ]
        if (today - date.fromisoformat(data["asof"])).days > STALE_DAYS:
            out.append(f"(Stats from {data['asof']}: due a refresh)")
        return out
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("weekday_stats.json unusable: %s", e)
        return []
