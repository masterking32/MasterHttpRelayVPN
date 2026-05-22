import pathlib
import sys
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from core.dns_cache import DnsCache
from core.quota_monitor import QuotaMonitor


class DnsQuotaTests(unittest.TestCase):
    def test_dns_cache_expiry(self):
        cache = DnsCache(ttl_s=1.0, max_items=64)
        cache.set("a.test", [(2, "1.1.1.1")])
        self.assertIsNotNone(cache.get("a.test"))
        cache._cache["a.test"].expires_at = time.time() - 1
        self.assertIsNone(cache.get("a.test"))

    def test_quota_monitor_states(self):
        qm = QuotaMonitor()
        qm.record("sid1", ok=True)
        self.assertEqual(qm.snapshot()["sid1"], "GOOD")
        for _ in range(5):
            qm.record("sid2", ok=False, error="quota exceeded")
        self.assertEqual(qm.snapshot()["sid2"], "COOLDOWN")
        self.assertEqual(qm.predict_exhaustion_risk("sid2"), "HIGH")

    def test_quota_success_rate_prediction(self):
        qm = QuotaMonitor()
        for _ in range(8):
            qm.record("sid3", ok=True)
        for _ in range(2):
            qm.record("sid3", ok=False, error="transient")
        self.assertGreaterEqual(qm.success_rate("sid3"), 0.75)
        self.assertEqual(qm.predict_exhaustion_risk("sid3"), "LOW")


if __name__ == "__main__":
    unittest.main()
