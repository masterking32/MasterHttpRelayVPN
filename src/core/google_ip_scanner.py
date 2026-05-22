"""
Google IP Scanner — finds the fastest reachable Google frontend IP.

Scans a list of candidate Google IPs via HTTPS (with SNI fronting), measures
latency, and reports results in a formatted table. Useful for finding the best
IP to configure in config.json when your current IP is blocked.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import ssl
import time
from dataclasses import dataclass
from typing import Optional

from .constants import CANDIDATE_IPS, GOOGLE_SCANNER_TIMEOUT, GOOGLE_SCANNER_CONCURRENCY

log = logging.getLogger("Scanner")


@dataclass
class ProbeResult:
    """Result of a single IP probe."""
    ip: str
    latency_ms: Optional[int] = None
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.latency_ms is not None


def _classify_fronted_failure(response: bytes, expected_host: str) -> str | None:
    text = response.decode("utf-8", errors="ignore")
    lower = text.lower()
    if "<html" in lower:
        if "login" in lower or "sign in" in lower:
            return "html_login_page"
        if "quota" in lower or "rate limit" in lower or "too many requests" in lower:
            return "quota_limit_page"
        return "html_non_json"
    if " 30" in text[:32] and "location:" in lower:
        return "redirect_loop"
    if "401" in text[:32] or "403" in text[:32]:
        return "auth_mismatch"
    if "500" in text[:32] or "502" in text[:32] or "503" in text[:32]:
        return "deployment_error"
    if response and not text.startswith("HTTP/"):
        return "invalid_http"
    if text.startswith("HTTP/") and ("application/json" in lower):
        body = text.split("\r\n\r\n", 1)[1] if "\r\n\r\n" in text else ""
        try:
            json.loads(body or "{}")
        except json.JSONDecodeError:
            return "invalid_json_response"
    if f"host: {expected_host}".lower() not in lower and "host:" in lower:
        return "auth_mismatch"
    return None


async def probe_via_fronted_h2(ip: str, sni: str, timeout: float, retries: int = 3) -> ProbeResult:
    base_delay = 0.2
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols(["h2", "http/1.1"])
    start_time = time.time()
    last_error = "probe_failed"
    for attempt in range(retries):
        writer = None
        try:
            # TLS warm-up + relay-aligned TLS path to front domain with explicit IPv4 target.
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(ip, 443, ssl=ctx, server_hostname=sni),
                timeout=timeout,
            )
            ssl_obj = writer.get_extra_info("ssl_object")
            if not ssl_obj:
                return ProbeResult(ip=ip, error="tls_warmup_failed")
            if ssl_obj.selected_alpn_protocol() == "h2":
                writer.write(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n")
                await writer.drain()
                head = await asyncio.wait_for(reader.read(256), timeout=timeout)
            else:
                req = f"HEAD / HTTP/1.1\r\nHost: {sni}\r\nConnection: close\r\n\r\n".encode()
                writer.write(req)
                await writer.drain()
                head = await asyncio.wait_for(reader.read(512), timeout=timeout)
            failure = _classify_fronted_failure(head, sni)
            if failure:
                return ProbeResult(ip=ip, error=failure)
            if not head:
                return ProbeResult(ip=ip, error="empty_response")
            return ProbeResult(ip=ip, latency_ms=int((time.time() - start_time) * 1000))
        except asyncio.TimeoutError:
            last_error = "timeout"
        except OSError as e:
            last_error = f"network_error:{e.strerror or str(e)}"
        except Exception as e:
            last_error = f"probe_failed:{type(e).__name__}"
        finally:
            if writer is not None:
                writer.close()
                with contextlib.suppress(Exception):
                    await writer.wait_closed()
        if attempt < retries - 1:
            await asyncio.sleep((base_delay * (2**attempt)) + random.uniform(0.0, 0.075))
    return ProbeResult(ip=ip, error=last_error)


async def _probe_ip(
    ip: str,
    sni: str,
    semaphore: asyncio.Semaphore,
    timeout: float,
) -> ProbeResult:
    """
    Probe a single IP via HTTPS with SNI fronting.

    Args:
        ip: The IP to probe (xxx.xxx.xxx.xxx).
        sni: The SNI hostname to use in TLS handshake.
        semaphore: Rate limiter to control concurrency.
        timeout: Timeout in seconds for the entire probe.

    Returns:
        ProbeResult with latency_ms (if successful) or error message.
    """
    async with semaphore:
        return await probe_via_fronted_h2(ip=ip, sni=sni, timeout=timeout)


async def run(front_domain: str) -> bool:
    """
    Scan all candidate Google IPs and display results.

    Args:
        front_domain: The SNI hostname to use (e.g. "www.google.com").

    Returns:
        True if at least one IP is reachable, False otherwise.
    """
    timeout = GOOGLE_SCANNER_TIMEOUT
    concurrency = GOOGLE_SCANNER_CONCURRENCY

    print()
    print(f"Scanning {len(CANDIDATE_IPS)} Google frontend IPs")
    print(f"  SNI: {front_domain}")
    print(f"  Timeout: {timeout}s per IP")
    print(f"  Concurrency: {concurrency} parallel probes")
    print()

    # Create semaphore to limit concurrency
    semaphore = asyncio.Semaphore(concurrency)

    # Launch all probes concurrently
    tasks = [
        _probe_ip(ip, front_domain, semaphore, timeout)
        for ip in CANDIDATE_IPS
    ]
    results = await asyncio.gather(*tasks)

    # Sort by latency (successful first, then by speed)
    results.sort(key=lambda r: (not r.ok, r.latency_ms or float("inf")))

    # Display results table
    print(f"{'IP':<20} {'LATENCY':<12} {'STATUS':<25}")
    print(f"{'-' * 20} {'-' * 12} {'-' * 25}")

    ok_count = 0
    for result in results:
        if result.ok:
            print(f"{result.ip:<20} {result.latency_ms:>8}ms   OK")
            ok_count += 1
        else:
            status = result.error or "unknown error"
            print(f"{result.ip:<20} {'—':<12} {status:<25}")

    print()
    print(f"Result: {ok_count} / {len(results)} reachable")

    if ok_count == 0:
        print("No Google IPs reachable from this network.")
        print()
        return False

    # Show top 3 fastest
    fastest = [r for r in results if r.ok][:3]
    print()
    print("Top 3 fastest IPs:")
    for i, result in enumerate(fastest, 1):
        print(f"  {i}. {result.ip} ({result.latency_ms}ms)")

    print()
    print(f"Recommended: Set \"google_ip\": \"{fastest[0].ip}\" in config.json")
    print()
    return True


def scan_sync(front_domain: str) -> bool:
    """
    Wrapper to run async scanner from sync context (e.g. main.py).

    Args:
        front_domain: The SNI hostname to use.

    Returns:
        True if at least one IP is reachable, False otherwise.
    """
    try:
        return asyncio.run(run(front_domain))
    except KeyboardInterrupt:
        print("\nScan interrupted by user.")
        return False
    except Exception as e:
        log.error(f"Scan failed: {e}")
        return False
