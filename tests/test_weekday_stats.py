import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scanner import weekday_stats as ws


class WeekdayStats(unittest.TestCase):
    def test_uses_tokyo_weekday_at_post_time(self):
        # 9:50am Sydney Wed 23 Dec = 22:50 UTC Tue
        out = ws.lines(datetime(2026, 12, 22, 22, 50, tzinfo=timezone.utc))
        self.assertIn("Wednesdays", out[0])
        self.assertIn("366 ticks", out[1])
        self.assertIn("no real lean", out[2])
        self.assertEqual(len(out), 4)

    def test_every_weekday_is_short_and_down_reads_down(self):
        for d in range(21, 26):
            out = ws.lines(datetime(2026, 12, d, 1, tzinfo=timezone.utc))
            self.assertEqual(len(out), 4)
            self.assertLess(len("\n".join(out)), 400)
        tue = ws.lines(datetime(2026, 12, 22, 1, tzinfo=timezone.utc))
        self.assertIn("full day down 52%", tue[2])

    def test_weekend_stale_and_bad_file(self):
        self.assertEqual(ws.lines(datetime(2026, 12, 26, 1, tzinfo=timezone.utc)), [])
        self.assertIn("refresh", ws.lines(datetime(2027, 3, 1, 1, tzinfo=timezone.utc))[-1])
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "x.json"
            self.assertEqual(ws.lines(datetime(2026, 12, 23, 1, tzinfo=timezone.utc), p), [])
            p.write_text(json.dumps({"days": {}}))
            self.assertEqual(ws.lines(datetime(2026, 12, 23, 1, tzinfo=timezone.utc), p), [])
