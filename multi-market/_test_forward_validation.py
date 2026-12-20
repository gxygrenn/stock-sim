# -*- coding: utf-8 -*-
from datetime import datetime, date, timedelta
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _audit_chain
import _forward_validation as F
import _intraday as I


class ForwardValidation(unittest.TestCase):
    def setUp(self):
        self.account = "cn_conservative"
        start = date(2026, 12, 22)
        self.bars = [[str(start + timedelta(days=i)), 10, 11] for i in range(5)]
        self.idx = [[b[0], 100, 100] for b in self.bars]

    def row(self, code="shA", group="blocked", version="v1", **extra):
        return dict({"study": F.STUDY, "account": self.account, "version": version,
                     "marketDate": "2026-12-21", "observedAt": "2026-12-21T10:00:00+08:00",
                     "candidateId": code, "code": code, "group": group}, **extra)

    def test_no_samples_and_wrong_market_day(self):
        row = self.row(marketDate="2026-12-22")
        self.assertEqual(F.evaluate([row], {}, "2026-12-29")["status"], "no_samples")
        self.assertEqual(F.evaluate([self.row()], {}, "2026-12-21")["status"], "no_samples")

    def test_excludes_unclosed_bar_and_missing_entry(self):
        cache = {"shA": self.bars, "sh000001": self.idx}
        report = F.evaluate([self.row()], cache, "2026-12-26")["results"][0]
        self.assertEqual(report["counts"]["notMature"], 1)
        cache["shA"] = self.bars[1:]
        report = F.evaluate([self.row()], cache, "2026-12-27")["results"][0]
        self.assertEqual(report["counts"]["missingData"], 1)

    def test_insufficient_and_same_stock_day_dedup(self):
        cache = {"shA": self.bars, "sh000001": self.idx}
        r = F.evaluate([self.row(), self.row(group="passed", observedAt="2026-12-21T11:00:00+08:00"),
                        self.row(version="v2")], cache, "2026-12-27")["results"]
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0]["status"], "insufficient")
        self.assertEqual(r[0]["groups"]["blocked"]["n"], 1)
        self.assertIsNone(r[0]["groups"]["blocked"]["meanNetPct"])
        self.assertEqual(r[0]["counts"]["duplicate"], 1)

    def test_descriptive_summary_uses_costs(self):
        cache, rows = {"sh000001": self.idx}, []
        for group in ("blocked", "passed"):
            for i in range(F.MIN_PER_GROUP):
                code = "sh%s%d" % (group, i)
                rows.append(self.row(code=code, group=group))
                cache[code] = self.bars
        report, = F.evaluate(rows, cache, "2026-12-27")["results"]
        self.assertEqual(report["status"], "descriptive")
        r = report["groups"]["blocked"]
        self.assertTrue(9 < r["meanNetPct"] < 10)
        self.assertEqual(r["meanNetPct"], r["meanExcessPct"])
        self.assertEqual(r["positiveNetCount"], F.MIN_PER_GROUP)

    def test_observe_future_once_and_keep_unknown(self):
        today = datetime.fromisoformat("2026-12-21T10:00:00+08:00")
        cid = {"code": "shA", "candidateId": "candidate"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.jsonl"
            F.observe(self.account, cid, {}, [], I._buy_gate, I._tech, path=path,
                      now=today - timedelta(days=1))
            self.assertFalse(path.exists())
            F.observe(self.account, cid, {}, [], I._buy_gate, I._tech, path=path, now=today)
            F.observe(self.account, cid, {}, [("R41", "hit")], I._buy_gate, I._tech, path=path, now=today)
            rows = _audit_chain.read_rows(path)
            self.assertTrue(_audit_chain.verify_rows(rows)[0])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["group"], "unknown")

    def test_us_market_date_crosses_midnight(self):
        t = datetime.fromisoformat("2026-12-22T00:00:00+08:00")
        self.assertEqual(str(F._market_day(t, "us")), "2026-12-21")


if __name__ == "__main__":
    unittest.main()
