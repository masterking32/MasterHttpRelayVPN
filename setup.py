#!/usr/bin/env python3
"""Interactive setup wizard for MasterHttpRelayVPN.

Writes a ready-to-use config.json by prompting only for the values
the user really has to choose. Everything else gets a sane default.

Run:
    python setup.py
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import string
import sys
from pathlib import Path

from src.core.config_sync import ConfigSyncManager, ConfigSyncError

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
EXAMPLE_PATH = HERE / "config.example.json"


def _c(code: str, text: str) -> str:
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return text
    return f"\033[{code}m{text}\033[0m"


def bold(t: str) -> str: return _c("1", t)
def cyan(t: str) -> str: return _c("36", t)
def green(t: str) -> str: return _c("32", t)
def yellow(t: str) -> str: return _c("33", t)
def red(t: str) -> str: return _c("31", t)
def dim(t: str) -> str: return _c("2", t)


def prompt(question: str, default: str | None = None) -> str:
    suffix = f" [{dim(default)}]" if default else ""
    while True:
        try:
            raw = input(f"{cyan('?')} {question}{suffix}: ").strip()
        except EOFError:
            print()
            sys.exit(1)
        if not raw and default is not None:
            return default
        if raw:
            return raw
        print(red("  value required"))


def prompt_yes_no(question: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        raw = input(f"{cyan('?')} {question} [{hint}]: ").strip().lower()
        if not raw:
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False


def random_auth_key(length: int = 32) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def load_base_config() -> dict:
    if EXAMPLE_PATH.exists():
        try:
            with EXAMPLE_PATH.open() as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "google_ip": "216.239.38.120",
        "front_domain": "www.google.com",
        "listen_host": "127.0.0.1",
        "http_port": 8085,
        "socks5_port": 1080,
        "log_level": "INFO",
        "verify_ssl": True,
        "lan_sharing": False,
        "relay_timeout": 25,
        "tls_connect_timeout": 15,
        "tcp_connect_timeout": 10,
        "direct_hosts": [],
        "hosts": {},
    }


def configure_apps_script(cfg: dict) -> dict:
    print()
    print(bold("Google Apps Script setup"))
    print(dim("  1. Open https://script.google.com -> New project"))
    print(dim("  2. Paste apps_script/Code.gs from this repo into the editor"))
    print(dim("  3. Set AUTH_KEY in Code.gs to the password below"))
    print(dim("  4. Deploy -> New deployment -> Web app"))
    print(dim("     Execute as: Me   |   Who has access: Anyone"))
    print(dim("  5. Copy the Deployment ID and paste it here"))
    print()

    ids_raw = prompt(
        "Deployment ID(s) - comma-separated for load balancing",
        default=None,
    )
    ids = [x.strip() for x in ids_raw.split(",") if x.strip()]
    if len(ids) == 1:
        cfg["script_id"] = ids[0]
        cfg.pop("script_ids", None)
    else:
        cfg["script_ids"] = ids
        cfg.pop("script_id", None)
    return cfg


def configure_network(cfg: dict) -> dict:
    print()
    print(bold("Network settings") + dim("  (press enter to accept defaults)"))
    cfg["lan_sharing"] = prompt_yes_no(
        "Enable LAN sharing?",
        default=bool(cfg.get("lan_sharing", False)),
    )

    default_host = str(cfg.get("listen_host", "127.0.0.1"))
    if cfg["lan_sharing"] and default_host == "127.0.0.1":
        default_host = "0.0.0.0"
    cfg["listen_host"] = prompt("Listen host", default=default_host)

    port = prompt(
        "HTTP proxy port",
        default=str(cfg.get("http_port", cfg.get("listen_port", 8085))),
    )
    try:
        cfg["http_port"] = int(port)
    except ValueError:
        cfg["http_port"] = 8085

    # SOCKS5 is always enabled at runtime; only port is configurable.
    sport = prompt("SOCKS5 port", default=str(cfg.get("socks5_port", 1080)))
    try:
        cfg["socks5_port"] = int(sport)
    except ValueError:
        cfg["socks5_port"] = 1080
    return cfg


def write_config(cfg: dict) -> None:
    if CONFIG_PATH.exists():
        backup = CONFIG_PATH.with_suffix(".json.bak")
        shutil.copy2(CONFIG_PATH, backup)
        print(yellow(f"  existing config.json backed up to {backup.name}"))
    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")


def _sync_runtime(cfg: dict) -> None:
    sync = ConfigSyncManager(HERE)
    artifacts = sync.sync_all_configs(cfg)
    (HERE / "apps_script" / "Code.gs").write_text(artifacts["apps_script/Code.gs"], encoding="utf-8")
    (HERE / "apps_script" / "cloudflare_worker.js").write_text(artifacts["apps_script/cloudflare_worker.js"], encoding="utf-8")
    CONFIG_PATH.write_text(artifacts["config.json"], encoding="utf-8")


def _load_existing_or_base() -> dict:
    if CONFIG_PATH.exists():
        with CONFIG_PATH.open(encoding="utf-8") as f:
            return json.load(f)
    return load_base_config()


def _edit_existing(cfg: dict) -> dict:
    print()
    print(bold("Edit existing config"))
    cfg["auth_key"] = prompt("auth_key", default=str(cfg.get("auth_key", random_auth_key())))
    cfg = configure_apps_script(cfg)
    cfg = configure_network(cfg)
    return cfg


def main_menu() -> str:
    print()
    print(bold("Main Menu"))
    print("  1) Create new config")
    print("  2) Edit existing config")
    print("  3) Validate deployments")
    print("  4) Sync configs to all files")
    print("  5) View quota status")
    print("  6) Advanced settings")
    print("  7) Exit")
    return prompt("Select option", default="7")


def main() -> int:
    print()
    print(bold("MasterHttpRelayVPN - setup wizard"))
    print(dim("Answer a few questions and we'll write config.json for you."))

    cfg = _load_existing_or_base()
    while True:
        choice = main_menu()
        if choice == "1":
            cfg = load_base_config()
            cfg["auth_key"] = prompt("auth_key", default=random_auth_key())
            cfg = configure_apps_script(cfg)
            cfg = configure_network(cfg)
            write_config(cfg)
            _sync_runtime(cfg)
            print(green("[OK] created and synchronized config/runtime artifacts"))
        elif choice == "2":
            cfg = _edit_existing(cfg)
            write_config(cfg)
            _sync_runtime(cfg)
            print(green("[OK] edited and synchronized config/runtime artifacts"))
        elif choice == "3":
            valid = bool(cfg.get("script_id") or cfg.get("script_ids"))
            print(green("[OK] deployment configuration looks present") if valid else red("[FAIL] missing script_id/script_ids"))
        elif choice == "4":
            try:
                _sync_runtime(cfg)
                print(green("[OK] sync complete"))
            except ConfigSyncError as exc:
                print(red(f"[FAIL] sync failed: {exc}"))
        elif choice == "5":
            print(yellow("[WARN] quota dashboard not yet implemented in setup.py"))
        elif choice == "6":
            print(dim("Advanced settings are edited through option #2 in this release."))
        elif choice == "7":
            print(dim("Done."))
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        print(dim("Cancelled."))
        sys.exit(130)
