from __future__ import annotations

import hashlib
import json
from pathlib import Path


class ConfigSyncError(RuntimeError):
    pass


class ConfigSyncManager:
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.config_path = repo_root / "config.json"
        self.code_gs_path = repo_root / "apps_script" / "Code.gs"
        self.worker_path = repo_root / "apps_script" / "cloudflare_worker.js"
        self.state_path = repo_root / ".config_sync_state.json"

    def sync_all_configs(self, config: dict) -> dict:
        if not isinstance(config, dict):
            raise ConfigSyncError("config must be a JSON object")
        script_ids = config.get("script_ids") or config.get("script_id")
        if not script_ids:
            raise ConfigSyncError("missing script_id/script_ids")
        auth_key = str(config.get("auth_key", "")).strip()
        if not auth_key:
            raise ConfigSyncError("missing auth_key")

        artifacts = {
            "config.json": self._normalized_config(config),
            "apps_script/Code.gs": self._sync_code_gs(auth_key),
            "apps_script/cloudflare_worker.js": self._sync_worker_psk(config),
        }
        self._write_sync_state(artifacts)
        return artifacts

    def _normalized_config(self, config: dict) -> str:
        return json.dumps(config, ensure_ascii=False, indent=2) + "\n"

    def _sync_code_gs(self, auth_key: str) -> str:
        content = self.code_gs_path.read_text(encoding="utf-8")
        marker = 'const AUTH_KEY = "'
        idx = content.find(marker)
        if idx < 0:
            raise ConfigSyncError("AUTH_KEY declaration not found in Code.gs")
        end = content.find('";', idx + len(marker))
        if end < 0:
            raise ConfigSyncError("AUTH_KEY declaration malformed in Code.gs")
        return content[: idx + len(marker)] + auth_key + content[end:]

    def _sync_worker_psk(self, config: dict) -> str:
        content = self.worker_path.read_text(encoding="utf-8")
        psk = str(config.get("exit_node", {}).get("psk") or config.get("auth_key", "")).strip()
        marker = 'const PSK = "'
        idx = content.find(marker)
        if idx < 0:
            raise ConfigSyncError("PSK declaration not found in cloudflare_worker.js")
        end = content.find('";', idx + len(marker))
        if end < 0:
            raise ConfigSyncError("PSK declaration malformed in cloudflare_worker.js")
        return content[: idx + len(marker)] + psk + content[end:]

    def _write_sync_state(self, artifacts: dict[str, str]) -> None:
        checksums = {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in artifacts.items()}
        self.state_path.write_text(json.dumps({"checksums": checksums}, indent=2) + "\n", encoding="utf-8")
