"""Heavyweights card: chart parsing, Nikkei point contributions, reads (no network)."""
from datetime import datetime, timedelta, timezone

from scanner import heavyweights as hw

CFG = {
    "nikkei": {"index": "^N225", "weights_asof": "test", "stocks": [
        {"symbol": "6857", "quote": "6857.T", "name": "Advantest", "weight": 12.0, "chips": True},
        {"symbol": "9983", "quote": "9983.T", "name": "Fast Retailing", "weight": 10.0},
    ]},
    "nasdaq": {"index": "^NDX", "stocks": [
        {"symbol": "NVDA", "quote": "NVDA", "name": "Nvidia"},
        {"symbol": "MSFT", "quote": "MSFT", "name": "Microsoft"},
    ]},
    "chips_index": "^SOX",
}


def q(prev, close, d="2026-12-18"):
    return {"prev": prev, "close": close, "pct": (close / prev - 1) * 100, "date": d}


def test_parse_chart_skips_missing_closes():
    payload = {"chart": {"result": [{"meta": {"exchangeTimezoneName": "Asia/Tokyo"},
                                     "timestamp": [1766016000, 1766102400, 1766188800],
                                     "indicators": {"quote": [{"close": [100.0, 110.0, None]}]}}]}}
    out = hw.parse_chart(payload)
    assert out["prev"] == 100.0 and out["close"] == 110.0 and round(out["pct"], 1) == 10.0


def test_parse_chart_bad_payload():
    assert hw.parse_chart({"chart": {"result": None}}) is None


def test_nikkei_points_and_narrow_read():
    quotes = {"^N225": q(60000, 60300), "6857.T": q(100, 102), "9983.T": q(100, 101)}
    lines = hw.nikkei_lines(CFG, quotes)
    # Advantest: 12% x 60,000 x 2% = 144 pts; Fast Retailing: 10% x 60,000 x 1% = 60 pts
    assert "≈+144 pts" in lines[1] and "≈+60 pts" in lines[1]
    assert "68% of the move" in lines[2] and "narrow" in lines[2]


def test_nikkei_heavyweights_against_index():
    quotes = {"^N225": q(60000, 60300), "6857.T": q(100, 99), "9983.T": q(100, 99.5)}
    assert "rest of the market drove it" in hw.nikkei_lines(CFG, quotes)[2]


def test_chip_flag_only_on_big_move():
    assert "watch whether they open up" in hw.chips_line(CFG, {"^SOX": q(100, 102)})
    assert "watch" not in hw.chips_line(CFG, {"^SOX": q(100, 100.5)})


def test_card_without_prices_still_posts():
    c = hw.build_card(CFG, {}, [], datetime(2026, 12, 20, tzinfo=timezone.utc))
    assert "Couldn't get stock prices" in c["description"] and "Earnings next 7 days" in c["description"]


def test_earnings_line_picks_tracked_names():
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    evs = [{"symbol": "NVDA", "t": now + timedelta(days=2), "when": "after the close"},
           {"symbol": "XYZ", "t": now + timedelta(days=1), "when": ""}]
    line = hw.earnings_line(CFG, evs, now)
    assert "Nvidia" in line and "XYZ" not in line
