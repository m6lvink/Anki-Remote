"""Find this machine's Tailscale address and manage an optional `tailscale serve` proxy.

Everything goes through the `tailscale` CLI, which works for a normal user on
Windows, macOS and Linux (the LocalAPI socket/pipe often needs admin rights).
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

CLI_CANDIDATES = [
    r"C:\Program Files\Tailscale\tailscale.exe",
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
    "/usr/local/bin/tailscale",
    "/usr/bin/tailscale",
]
ADMIN_DNS_URL = "https://login.tailscale.com/admin/dns"


@dataclass
class TailscaleInfo:
    ip: str
    dns_name: str  # e.g. "desktop.tailnet.ts.net", "" when MagicDNS is off
    running: bool


def find_cli() -> Optional[str]:
    found = shutil.which("tailscale")
    if found:
        return found
    for path in CLI_CANDIDATES:
        if os.path.isfile(path):
            return path
    return None


def _run(args: list[str], timeout: float = 5.0) -> subprocess.CompletedProcess:
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW: no console flash
    return subprocess.run(
        args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, **kwargs
    )


def parse_status(text: str) -> Optional[TailscaleInfo]:
    try:
        data = json.loads(text)
    except ValueError:
        return None
    me = data.get("Self") or {}
    ipv4 = [ip for ip in me.get("TailscaleIPs") or [] if ":" not in ip]
    if not ipv4:
        return None
    return TailscaleInfo(
        ip=ipv4[0],
        dns_name=(me.get("DNSName") or "").rstrip("."),
        running=data.get("BackendState") == "Running",
    )


def get_info(cli: Optional[str] = None) -> Optional[TailscaleInfo]:
    cli = cli or find_cli()
    if not cli:
        return None
    try:
        proc = _run([cli, "status", "--json"])
    except (OSError, subprocess.SubprocessError):
        return None
    info = parse_status(proc.stdout)
    return info if info and info.running else None


def peer_names(text: str) -> dict[str, str]:
    """Map each tailnet IP to its device name, from `status --json` output."""
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    names: dict[str, str] = {}
    for peer in list((data.get("Peer") or {}).values()) + [data.get("Self") or {}]:
        name = peer.get("HostName") or (peer.get("DNSName") or "").split(".")[0]
        for ip in peer.get("TailscaleIPs") or []:
            names[ip] = name
    return names


def device_names(cli: Optional[str] = None) -> dict[str, str]:
    cli = cli or find_cli()
    if not cli:
        return {}
    try:
        return peer_names(_run([cli, "status", "--json"]).stdout)
    except (OSError, subprocess.SubprocessError):
        return {}


def lan_ip() -> str:
    """Best-guess LAN address without sending any packets (works offline)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---- tailscale serve (HTTPS) ---------------------------------------------------------


def serve_is_ours(status_text: str, https_port: int, local_port: int) -> bool:
    """True if serve status proxies https_port to our local port."""
    try:
        web = (json.loads(status_text) or {}).get("Web") or {}
    except ValueError:
        return False
    for hostport, cfg in web.items():
        if not hostport.endswith(f":{https_port}"):
            continue
        for handler in (cfg.get("Handlers") or {}).values():
            proxy = handler.get("Proxy", "")
            if proxy.rstrip("/").endswith(f":{local_port}"):
                return True
    return False


def serve_status(https_port: int, local_port: int, cli: Optional[str] = None) -> bool:
    cli = cli or find_cli()
    if not cli:
        return False
    try:
        proc = _run([cli, "serve", "status", "--json"])
    except (OSError, subprocess.SubprocessError):
        return False
    return serve_is_ours(proc.stdout, https_port, local_port)


def serve_command(https_port: int, local_port: int) -> str:
    return f"tailscale serve --bg --yes --https={https_port} http://127.0.0.1:{local_port}"


def enable_serve(https_port: int, local_port: int, cli: Optional[str] = None) -> tuple[bool, str]:
    """Start the HTTPS proxy. Returns (ok, message for the user)."""
    cli = cli or find_cli()
    if not cli:
        return False, "Tailscale CLI not found."
    args = [cli, "serve", "--bg", "--yes", f"--https={https_port}", f"http://127.0.0.1:{local_port}"]
    try:
        proc = _run(args, timeout=30)
    except subprocess.TimeoutExpired:
        return False, (
            "Tailscale didn't answer in time. HTTPS may need to be enabled for your tailnet at "
            f"{ADMIN_DNS_URL}, then try again."
        )
    except OSError as e:
        return False, str(e)
    if serve_status(https_port, local_port, cli):
        return True, "HTTPS is on."
    out = (proc.stdout + proc.stderr).strip()
    return False, out or f"tailscale serve exited with code {proc.returncode}"


def disable_serve(https_port: int, cli: Optional[str] = None) -> tuple[bool, str]:
    cli = cli or find_cli()
    if not cli:
        return False, "Tailscale CLI not found."
    try:
        proc = _run([cli, "serve", f"--https={https_port}", "off"], timeout=15)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()
