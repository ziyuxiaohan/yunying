from datetime import datetime, timedelta
import json
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs

from scripts import jushuitan_purchasein as probe


class FakeClient:
    def __init__(self, pages):
        self.pages = iter(pages)
        self.queries = []

    def query(self, biz):
        self.queries.append(biz)
        return next(self.pages)


def page(rows, next_page=False):
    return {"code": 0, "data": {"datas": rows, "has_next": next_page, "data_count": len(rows)}}


def row(io_id=1, status="Confirmed", price="1.2345"):
    return {"io_id": io_id, "status": status, "ts": 1,
            "items": [{"ioi_id": 2, "cost_price": price, "qty": 3}]}


class PurchaseProbeTests(unittest.TestCase):
    @patch.object(probe.request, "build_opener")
    def test_sku_query_is_bounded_and_only_uses_documented_read_endpoint(self, opener):
        opener.return_value.open.return_value = io.BytesIO(b'{"code":190}')
        client = probe.PurchaseClient("fake-key", "fake-secret", "fake-token")
        self.assertEqual(client.query_skus(["SYN-SKU-01"])["code"], 190)
        req = opener.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url, probe.SKU_URL)
        biz = json.loads(parse_qs(req.data.decode())["biz"][0])
        self.assertEqual(biz["sku_ids"], "SYN-SKU-01")
        for invalid in ([], ["x"] * 21, ["x,y"], [""]):
            with self.assertRaises(probe.ProbeError):
                client.query_skus(invalid)
        with self.assertRaises(probe.ProbeError):
            client._request("https://untrusted.example", {})

    def run_probe(self, pages, days=1, limit=100):
        client = FakeClient(pages)
        with tempfile.TemporaryDirectory() as directory:
            begin = datetime(2026, 12, 1)
            summary = probe.collect(client, begin, begin + timedelta(days=days), directory,
                                    max_requests=limit, interval=0)
            saved = json.loads((Path(directory) / "summary.json").read_text())
            self.assertEqual(saved["complete"], summary["complete"])
        return summary, client

    def test_month_is_split_below_seven_days_and_all_statuses_explicit(self):
        begin = datetime(2026, 11, 1)
        windows = list(probe.time_windows(begin, begin + timedelta(days=30)))
        self.assertEqual(len(windows), 5)
        for start, stop in windows:
            biz = probe.build_biz(start, stop)
            self.assertLessEqual(stop - start, timedelta(days=7))
            self.assertEqual(set(biz["statuss"]), set(probe.STATUSES))
        self.assertEqual(windows[0][0], begin)
        self.assertTrue(all(left[1] == right[0] for left, right in zip(windows, windows[1:])))

    def test_pagination_and_overlapping_windows_deduplicate(self):
        summary, client = self.run_probe([page([row(1)], True), page([row(2)]), page([row(2)])], days=7)
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["unique_documents"], 2)
        self.assertEqual(summary["duplicates"], 1)
        self.assertEqual([biz["page_index"] for biz in client.queries], [1, 2, 1])
        self.assertEqual(summary["price_max_decimal_places"], 4)

    def test_api_error_whitelist_and_untrusted_message_are_redacted(self):
        summary, _ = self.run_probe([{"code": 110, "msg": "IP白名单拒绝：211.23.28.20 secret-token"}])
        self.assertFalse(summary["complete"])
        self.assertIn("211.23.28.20", summary["error"])
        self.assertNotIn("secret-token", json.dumps(summary))
        self.assertNotIn("secret", probe.platform_failure({"code": 999, "msg": "secret"}))

    def test_page_limit_never_marks_partial_batch_complete(self):
        summary, _ = self.run_probe([page([row()], True)], limit=1)
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["requests"], 1)

    def test_resume_reuses_matching_pages_and_rejects_different_query(self):
        begin, end = datetime(2026, 12, 1), datetime(2026, 12, 2)
        with tempfile.TemporaryDirectory() as directory:
            first = probe.collect(FakeClient([page([row(1)], True)]), begin, end, directory,
                                  max_requests=1, interval=0)
            self.assertFalse(first["complete"])
            client = FakeClient([page([row(2)])])
            result = probe.collect(client, begin, end, directory, interval=0, resume=True)
            self.assertTrue(result["complete"])
            self.assertEqual(result["cached_pages"], 1)
            self.assertEqual(result["network_requests"], 1)
            self.assertEqual(result["unique_documents"], 2)
            result = probe.collect(FakeClient([]), begin, end, directory, page_size=2,
                                   interval=0, resume=True)
            self.assertFalse(result["complete"])

    def test_resume_retries_previous_platform_failure(self):
        begin, end = datetime(2026, 12, 1), datetime(2026, 12, 2)
        with tempfile.TemporaryDirectory() as directory:
            first = probe.collect(FakeClient([{"code": 110, "msg": "IP白名单拒绝"}]),
                                  begin, end, directory, interval=0)
            self.assertFalse(first["complete"])
            result = probe.collect(FakeClient([page([row(1)])]), begin, end, directory,
                                   interval=0, resume=True)
            self.assertTrue(result["complete"])
            self.assertEqual(result["network_requests"], 1)
            self.assertEqual(result["cached_pages"], 0)

    def test_empty_or_repeated_continuation_stops(self):
        for pages in ([page([], True)], [page([row()], True), page([row()], True)]):
            summary, _ = self.run_probe(pages)
            self.assertFalse(summary["complete"])

    def test_live_null_final_page_is_empty_but_null_continuation_is_invalid(self):
        summary, _ = self.run_probe([{"code": 0, "data": {"datas": None, "has_next": False}}])
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["unique_documents"], 0)
        summary, _ = self.run_probe([{"code": 0, "data": {"datas": None, "has_next": True}}])
        self.assertFalse(summary["complete"])

    def test_zero_missing_invalid_prices_and_unknown_status_not_silently_accepted(self):
        rows = [row(1, price="0"), row(2, price=None), row(3, status="unexpected", price="NaN")]
        summary, _ = self.run_probe([page(rows)])
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["price_zero"], 1)
        self.assertEqual(summary["price_empty"], 1)
        self.assertEqual(summary["price_invalid"], 1)
        self.assertEqual(summary["status_counts"]["unknown_or_missing"], 1)
        self.assertNotIn("unexpected", json.dumps(summary))


if __name__ == "__main__":
    unittest.main()
