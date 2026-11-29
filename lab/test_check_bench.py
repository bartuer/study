import contextlib
import copy
import io
import unittest

from check_bench import LANES, table, valid


class BenchGateTest(unittest.TestCase):
    def report(self, lane):
        return dict(
            kind="runtime", container="ipad-lark", userAgent="iPad Lark", maxTouchPoints=5,
            status="complete", test_set="deck20-v1", reference_set_loaded=True,
            **dict(zip(("task", "runtime", "model", "device"), lane)),
            metrics=dict(samples=20, steady_samples=19, first_result_ms=10, p50_ms=10, p95_ms=10,
                         network_body_bytes=100, cached_body_bytes=0, byte_measurement="response-body",
                         wer=dict(units=20, rate=0)),
        )

    def test_rejects_smoke_desktop_partial_and_missing_metrics(self):
        good = self.report(LANES[0])
        self.assertTrue(valid(good, "ipad-lark"))
        for changes in (
            {"test_set": "public-smoke"}, {"userAgent": "desktop"},
            {"reference_set_loaded": False}, {"status": "error"}, {"metrics": {}},
        ):
            self.assertFalse(valid(good | changes, "ipad-lark"))
        bad = copy.deepcopy(good)
        bad["metrics"]["p95_ms"] = float("nan")
        self.assertFalse(valid(bad, "ipad-lark"))

    def test_gate_requires_matching_offline_set_not_online_cache_hit(self):
        rows = []
        for lane in LANES:
            online = self.report(lane)
            rows.extend(((online, "online:1"), (online | {
                "offline": True, "second_open": True, "offline_second_open": True
            }, "offline:1")))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(table(rows))
            rows[-1] = (rows[-1][0] | {"test_set": "different"}, "offline:1")
            self.assertFalse(table(rows))


if __name__ == "__main__":
    unittest.main()
