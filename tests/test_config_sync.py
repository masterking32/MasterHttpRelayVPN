import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
import sys
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from core.config_sync import ConfigSyncManager


class ConfigSyncTests(unittest.TestCase):
    def test_sync_updates_codegs_and_worker(self):
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td)
            (repo / "apps_script").mkdir()
            (repo / "apps_script" / "Code.gs").write_text('const AUTH_KEY = "OLD";\n', encoding="utf-8")
            (repo / "apps_script" / "cloudflare_worker.js").write_text('const PSK = "OLD";\n', encoding="utf-8")
            cfg = {"script_id": "abc", "auth_key": "NEWKEY", "exit_node": {"psk": "NEWPSK"}}
            sync = ConfigSyncManager(repo)
            artifacts = sync.sync_all_configs(cfg)
            self.assertIn('const AUTH_KEY = "NEWKEY";', artifacts["apps_script/Code.gs"])
            self.assertIn('const PSK = "NEWPSK";', artifacts["apps_script/cloudflare_worker.js"])
            state = json.loads((repo / ".config_sync_state.json").read_text(encoding="utf-8"))
            self.assertIn("checksums", state)


if __name__ == "__main__":
    unittest.main()
