# -*- coding: utf-8 -*-
import datetime as dt
import unittest
from unittest.mock import patch

import server
from server import sim_engine as E


class ReviewRescan(unittest.TestCase):
    def setUp(self):
        self.code = "sh600000"
        server.set_account("cn_conservative")
        self.s = server.default_state()
        self.s["pool"] = [{"code": self.code, "name": "测试"}]
        self.s["config"].update(sigScore=4, buySigFloor=1, autoTrade=False)
        self.s["pendingReview"] = [{"code": self.code, "name": "测试", "candidateId": "a" * 32,
                                    "queuedAt": "2026-12-18 19:37:00", "state": "waiting"}]
        self.s["signals"] = {self.code: {"delta": 6}}
        self.fresh = {self.code: {"time": "2026-12-21 09:40", "price": 10}}
        self.news = [{"title": "旧快讯", "hits": ["测试"], "action": "待执行", "score": 9}]
        self.monday = dt.datetime(2026, 12, 21, 9, 42)

    def run_scan(self, *, quote=None, signal=None, now=None, refresh_ok=True, compute_ok=True):
        now = now or self.monday
        s = self.s

        def refresh(state):
            if refresh_ok:
                state["poolQuote"] = dict(quote if quote is not None else self.fresh)
            return ""

        def compute(state):
            if not compute_ok:
                raise ValueError("模拟信号取数失败")
            state["signals"] = {self.code: {"delta": 6} if signal is None else signal}

        with (patch.object(E, "datetime", wraps=dt.datetime) as clock,
              patch.object(E, "age_hours", return_value=62), patch.object(E, "now_str", return_value=str(now)),
              patch.object(server, "in_trading_hours", side_effect=server.cn_trading),
              patch.object(server, "refresh_prices", side_effect=refresh),
              patch.object(E, "compute_signals", side_effect=compute),
              patch.object(E, "check_stops", return_value=0), patch.object(E, "check_trims", return_value=0),
              patch.object(E, "market_regime"), patch.object(E, "fetch_news", return_value=[]),
              patch.object(server, "execute_approved", return_value=0), patch.object(E, "save_state"),
              patch.object(server, "run_council", side_effect=ValueError("模拟无初审")), patch.object(E, "log")):
            clock.now.return_value = now
            return E.scan(s)

    def test_weekend_then_reopen_with_new_id_only_after_scan(self):
        self.run_scan(now=dt.datetime(2026, 12, 20, 14, 0))
        self.assertEqual(self.s["pendingReview"], [])
        E.enqueue_review_candidates(self.s, self.news)
        self.assertEqual(self.s["pendingReview"], [])
        self.run_scan()
        row, = self.s["pendingReview"]
        self.assertNotEqual(row["candidateId"], "a" * 32)
        self.assertEqual(row["state"], "waiting")
        self.assertEqual(row["px"], 10)
        self.assertEqual(self.s["expiredReviews"][0]["candidateId"], "a" * 32)
        self.assertNotIn(self.code, self.s["reviewed"])
        self.assertNotIn(self.code, self.s["reviewRescan"])

    def test_stale_quote_or_failed_refresh_does_not_requeue(self):
        self.s["poolQuote"] = self.fresh
        self.run_scan(refresh_ok=False)
        self.assertEqual(self.s["pendingReview"], [])
        self.run_scan(quote={self.code: {"time": "2026-12-18 14:59", "price": 11}})
        self.assertEqual(self.s["pendingReview"], [])
        self.assertIn(self.code, self.s["reviewRescan"])

    def test_signal_failure_or_weak_signal_does_not_requeue(self):
        self.run_scan(compute_ok=False)
        self.run_scan(signal={"delta": 6, "notes": ["技术面数据不可用"]})
        self.run_scan(signal={"delta": 1})
        self.assertEqual(self.s["pendingReview"], [])

    def test_us_quote_session_uses_eastern_date(self):
        us = dt.datetime(2026, 12, 22, 0, 40)
        self.assertTrue(E._reentry_quote_is_fresh("us", {"time": "2026-12-21 11:39", "price": 10}, us))
        self.assertFalse(E._reentry_quote_is_fresh("us", {"time": "2026-12-21 03:59", "price": 10}, us))

    def test_legacy_approved_link_only_when_unique(self):
        p, = self.s["pendingReview"]
        p.pop("candidateId")
        p.update(state="approved", reviewedAt=str(self.monday), review={"verdict": "BUY"})
        self.s["reviewLog"] = [dict(code=self.code, verdict="BUY", queued=True, reviewedAt=str(self.monday))]
        E._restore_review_ids(self.s)
        self.assertEqual(p["candidateId"], self.s["reviewLog"][0]["candidateId"])
        p.pop("candidateId")
        row = self.s["reviewLog"][0]
        row.pop("candidateId")
        self.s["reviewLog"].append(dict(row))
        E._restore_review_ids(self.s)
        self.assertTrue(all("candidateId" not in r for r in self.s["reviewLog"]))


if __name__ == "__main__":
    unittest.main()
