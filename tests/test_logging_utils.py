import logging
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from core.logging_utils import PrettyFormatter


class LoggingUtilsTests(unittest.TestCase):
    def test_metadata_suffix_rendered(self):
        fmt = PrettyFormatter(use_color=False)
        rec = logging.LogRecord(
            name="Proxy", level=logging.INFO, pathname=__file__, lineno=1, msg="relay event", args=(), exc_info=None
        )
        rec.request_type = "POST"
        rec.status_code = 200
        rec.success = True
        out = fmt.format(rec)
        self.assertIn("request_type=POST", out)
        self.assertIn("status_code=200", out)
        self.assertIn("success=True", out)


if __name__ == "__main__":
    unittest.main()
