import asyncio
import pathlib
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from core.google_ip_scanner import _classify_fronted_failure, probe_via_fronted_h2


class ScannerProbeTests(unittest.IsolatedAsyncioTestCase):
    def test_html_detection(self):
        err = _classify_fronted_failure(b"HTTP/1.1 200 OK\r\n\r\n<html>login</html>", "www.google.com")
        self.assertEqual(err, "html_login_page")

    def test_invalid_json_detection(self):
        payload = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{bad-json"
        err = _classify_fronted_failure(payload, "www.google.com")
        self.assertEqual(err, "invalid_json_response")

    async def test_timeout_retry_behavior(self):
        with patch("core.google_ip_scanner.asyncio.open_connection", new=AsyncMock(side_effect=asyncio.TimeoutError)):
            with patch("core.google_ip_scanner.asyncio.sleep", new=AsyncMock()) as sleep_mock:
                result = await probe_via_fronted_h2("8.8.8.8", "www.google.com", timeout=0.01, retries=3)
        self.assertFalse(result.ok)
        self.assertEqual(result.error, "timeout")
        self.assertEqual(sleep_mock.await_count, 2)

    async def test_restricted_network_html_classification(self):
        fake_reader = AsyncMock()
        fake_reader.read = AsyncMock(return_value=b"HTTP/1.1 200 OK\r\n\r\n<html>Sign In</html>")
        fake_writer = Mock()
        fake_writer.write = Mock()
        fake_writer.close = Mock()
        fake_writer.drain = AsyncMock(return_value=None)
        fake_writer.wait_closed = AsyncMock(return_value=None)
        fake_ssl = type("SSL", (), {"selected_alpn_protocol": lambda self: "http/1.1"})()
        fake_writer.get_extra_info = lambda key: fake_ssl if key == "ssl_object" else None
        with patch("core.google_ip_scanner.asyncio.open_connection", new=AsyncMock(return_value=(fake_reader, fake_writer))):
            result = await probe_via_fronted_h2("1.1.1.1", "www.google.com", timeout=0.1, retries=1)
        self.assertFalse(result.ok)
        self.assertEqual(result.error, "html_login_page")


if __name__ == "__main__":
    unittest.main()
