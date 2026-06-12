#!/usr/bin/env python3
"""
device_vendor_simulator.py — IoT Device Simulator (only sensor1, sensor2)
Supports command‑line arguments and automatic token persistence.
"""

import asyncio
import json
import random
import sys
import argparse
import requests
import websockets
from datetime import datetime
from pathlib import Path

# ═══════════════════════════════════════════════════════════════
# Terminal colors
# ═══════════════════════════════════════════════════════════════
class C:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    GREEN   = "\033[92m"
    CYAN    = "\033[96m"
    YELLOW  = "\033[93m"
    RED     = "\033[91m"
    MAGENTA = "\033[95m"
    DIM     = "\033[2m"
    BLUE    = "\033[94m"
    WHITE   = "\033[97m"

def log(tag: str, msg: str, color: str = C.WHITE):
    t = datetime.now().strftime("%H:%M:%S")
    icons = {
        "INFO": f"{C.CYAN}ℹ{C.RESET}",
        "OK":   f"{C.GREEN}✓{C.RESET}",
        "WARN": f"{C.YELLOW}⚠{C.RESET}",
        "ERR":  f"{C.RED}✗{C.RESET}",
        "SEND": f"{C.MAGENTA}↑{C.RESET}",
        "RECV": f"{C.BLUE}↓{C.RESET}",
        "WAIT": f"{C.YELLOW}⏳{C.RESET}",
    }
    icon = icons.get(tag, "·")
    print(f"  {C.DIM}{t}{C.RESET}  {icon}  {color}{msg}{C.RESET}")

# ═══════════════════════════════════════════════════════════════
# Helper functions to build URLs
# ═══════════════════════════════════════════════════════════════
def get_ws_url(host: str, use_https: bool) -> str:
    """Build WebSocket URL (wss:// or ws://) based on host and https flag."""
    if use_https or host.startswith("https://"):
        base = host.replace("https://", "wss://").replace("http://", "wss://")
    else:
        base = host.replace("https://", "ws://").replace("http://", "ws://")
    base = base.rstrip("/")
    return f"{base}/ws/device/"

def get_origin(host: str, use_https: bool) -> str:
    """Build Origin header (e.g. https://example.com) for WebSocket handshake."""
    if use_https or host.startswith("https://"):
        scheme = "https"
    else:
        scheme = "http"
    clean_host = host.split("://")[-1].split("/")[0]
    return f"{scheme}://{clean_host}"

def get_http_base(host: str, use_https: bool) -> str:
    """Return base HTTP URL for registration."""
    scheme = "https" if (use_https or host.startswith("https://")) else "http"
    clean_host = host.split("://")[-1].split("/")[0]
    return f"{scheme}://{clean_host}"

# ═══════════════════════════════════════════════════════════════
# Session management (store/load token based on host and unique_id)
# ═══════════════════════════════════════════════════════════════
def session_filename(host: str, unique_id: str) -> str:
    """Generate a unique session filename for each server and device."""
    import hashlib
    host_clean = host.split("://")[-1].split("/")[0].replace(":", "_")
    safe_id = unique_id.replace("/", "_").replace("\\", "_")
    return f"device_vendor_session_{host_clean}_{safe_id}.json"

def save_session(host: str, unique_id: str, token: str) -> None:
    fname = session_filename(host, unique_id)
    data = {"host": host, "unique_id": unique_id, "token": token}
    try:
        with open(fname, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        log("INFO", f"Token saved to {C.CYAN}{fname}{C.RESET}")
    except Exception as e:
        log("WARN", f"Failed to save token: {e}", C.YELLOW)

def load_session(host: str, unique_id: str) -> str | None:
    fname = session_filename(host, unique_id)
    try:
        with open(fname, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("host") == host and data.get("unique_id") == unique_id:
            return data.get("token")
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        pass
    return None

def clear_session(host: str, unique_id: str) -> None:
    fname = session_filename(host, unique_id)
    try:
        Path(fname).unlink(missing_ok=True)
        log("INFO", f"Session file {C.CYAN}{fname}{C.RESET} deleted")
    except Exception:
        pass

# ═══════════════════════════════════════════════════════════════
# Step 1: Device registration (handles HTTP redirects)
# ═══════════════════════════════════════════════════════════════
def register_device(host: str, serial: str, unique_id: str, vendor_id: str, use_https: bool) -> dict:
    http_base = get_http_base(host, use_https)
    url = f"{http_base}/api/v1/device/register/"
    log("INFO", f"Registering device at {C.CYAN}{url}{C.RESET}")
    log("INFO", f"unique_id={C.YELLOW}{unique_id}{C.RESET}  serial={C.YELLOW}{serial}{C.RESET}  vendor={C.YELLOW}{vendor_id}{C.RESET}")

    try:
        resp = requests.post(
            url,
            json={"serial": serial, "unique_id": unique_id, "vendor_id": vendor_id},
            timeout=10,
            allow_redirects=False
        )
    except requests.exceptions.ConnectionError:
        log("ERR", f"Cannot connect to {host}. Is the server running?", C.RED)
        sys.exit(1)

    # Handle redirect (e.g. HTTP -> HTTPS)
    if resp.status_code in (301, 302) and 'location' in resp.headers:
        new_url = resp.headers['location']
        if new_url.startswith('https://'):
            log("INFO", "Redirected to HTTPS — retrying with secure connection...")
            return register_device(host, serial, unique_id, vendor_id, use_https=True)
        else:
            log("ERR", f"Redirect to non-HTTPS location: {new_url}", C.RED)
            sys.exit(1)

    if resp.status_code != 201:
        log("ERR", f"Registration failed — HTTP {resp.status_code}", C.RED)
        try:
            detail = resp.json()
            log("ERR", json.dumps(detail, ensure_ascii=False), C.RED)
        except:
            log("ERR", resp.text[:300], C.RED)
        sys.exit(1)

    data = resp.json()
    log("OK", f"Registration successful!  auth_code: {C.BOLD}{C.YELLOW}{data['auth_code']}{C.RESET}")
    return data   # includes token, auth_code, expires_at

# ═══════════════════════════════════════════════════════════════
# Step 2: Wait for pairing (WebSocket)
# ═══════════════════════════════════════════════════════════════
async def wait_for_pairing(ws_url: str, token: str, origin: str) -> None:
    uri = f"{ws_url}?token={token}"
    log("INFO", f"Connecting WebSocket for pairing (Origin: {origin})...")
    try:
        async with websockets.connect(uri, ping_interval=20, additional_headers={"Origin": origin}) as ws:
            async for raw in ws:
                msg = json.loads(raw)
                typ = msg.get("type")
                if typ == "waiting":
                    log("WAIT", "Waiting for auth_code to be entered in the user panel...")
                elif typ == "paired":
                    log("OK", f"{C.GREEN}Paired!{C.RESET}")
                    return
                elif typ == "connected":
                    log("OK", "Device already paired — connected directly")
                    return
    except websockets.exceptions.ConnectionClosedError as e:
        if e.code == 4000:
            log("OK", "Pairing connection closed properly — ready to reconnect")
            return
        elif e.code == 4003:
            log("ERR", "Invalid or expired token (4003)", C.RED)
            sys.exit(1)
        else:
            log("ERR", f"WebSocket error: code {e.code}", C.RED)
            raise

# ═══════════════════════════════════════════════════════════════
# Step 3: Active data transmission (only sensor1, sensor2)
# ═══════════════════════════════════════════════════════════════
async def run_active(ws_url: str, token: str, origin: str, interval: float, max_retries: int) -> None:
    uri = f"{ws_url}?token={token}"
    retries = 0

    while retries <= max_retries:
        try:
            async with websockets.connect(
                uri,
                ping_interval=20,
                ping_timeout=10,
                additional_headers={"Origin": origin}
            ) as ws:
                retries = 0
                log("OK", f"{C.GREEN}Device active — starting data transmission (every {interval}s){C.RESET}")

                async def sender():
                    while True:
                        payload = {
                            "sensor1": round(random.uniform(20.0, 40.0), 1),
                            "sensor2": round(random.uniform(30.0, 95.0), 1),
                        }
                        await ws.send(json.dumps(payload))
                        log("SEND", f"sensor1={payload['sensor1']}  sensor2={payload['sensor2']}")
                        await asyncio.sleep(interval)

                async def receiver():
                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                            if msg.get("type") == "command":
                                cmd = msg.get("command", {})
                                relay_key = cmd.get("relay_key")
                                status = cmd.get("status")
                                if relay_key and status is not None:
                                    log("RECV", f"📢 Relay command: {relay_key} → {'ON' if status else 'OFF'}", C.YELLOW)
                                else:
                                    log("RECV", f"📩 Command: {json.dumps(cmd)}", C.YELLOW)
                        except Exception:
                            pass

                await asyncio.gather(sender(), receiver())

        except websockets.exceptions.ConnectionClosedError as e:
            if e.code == 4003:
                log("ERR", "Token expired or invalid — session will be cleared", C.RED)
                return
            log("WARN", f"Connection closed (code {e.code}) — retrying...", C.YELLOW)
            retries += 1
            if retries <= max_retries:
                wait = min(2 ** retries, 30)
                log("WAIT", f"Waiting {wait} seconds...")
                await asyncio.sleep(wait)
        except OSError as e:
            log("ERR", f"Network error: {e}", C.RED)
            retries += 1
            await asyncio.sleep(5)

    log("ERR", "Exhausted retries. Exiting.", C.RED)

# ═══════════════════════════════════════════════════════════════
# Main function
# ═══════════════════════════════════════════════════════════════
async def main():
    parser = argparse.ArgumentParser(description="IoT Device Simulator (sensor1, sensor2) with automatic token persistence")
    parser.add_argument("--host", default="http://127.0.0.1:8000",
                        help="Server address (e.g. http://localhost:8000 or https://nexacore.deviot.ir)")
    parser.add_argument("--serial", required=True,
                        help="Device serial (e.g. 001BLK9150-3C54979E48EF)")
    parser.add_argument("--unique-id", required=True,
                        help="Device unique_id (e.g. U0019150-3C54979E48EF)")
    parser.add_argument("--vendor", required=True,
                        help="Vendor ID (e.g. 001)")
    parser.add_argument("--interval", type=float, default=2.0,
                        help="Data sending interval in seconds (default: 2)")
    parser.add_argument("--retries", type=int, default=5,
                        help="Number of reconnect attempts (default: 5)")
    parser.add_argument("--https", action="store_true",
                        help="Force HTTPS/WSS (if host does not start with https://)")
    parser.add_argument("--reset", action="store_true",
                        help="Clear saved session and register again")
    parser.add_argument("--token", help="Use token directly (skip registration)")

    args = parser.parse_args()

    # Determine whether to use HTTPS
    use_https = args.https or args.host.startswith("https://")

    # Build required URLs
    ws_url = get_ws_url(args.host, use_https)
    origin = get_origin(args.host, use_https)

    # Banner and settings display
    print(f"\n{C.CYAN}{C.BOLD}╔════════════════════════════════════════╗{C.RESET}")
    print(f"{C.CYAN}{C.BOLD}║   IoT Device Simulator — Vendor Edition   ║{C.RESET}")
    print(f"{C.CYAN}{C.BOLD}╚════════════════════════════════════════╝{C.RESET}\n")
    print(f"  {C.DIM}Host      :{C.RESET} {C.CYAN}{args.host}{C.RESET}")
    print(f"  {C.DIM}Serial    :{C.RESET} {C.YELLOW}{args.serial}{C.RESET}")
    print(f"  {C.DIM}Unique ID :{C.RESET} {C.YELLOW}{args.unique_id}{C.RESET}")
    print(f"  {C.DIM}Vendor ID :{C.RESET} {C.YELLOW}{args.vendor}{C.RESET}")
    print(f"  {C.DIM}Interval  :{C.RESET} {args.interval}s")
    print(f"  {C.DIM}WebSocket :{C.RESET} {C.DIM}{ws_url}{C.RESET}\n")

    # Token handling
    token = None
    if args.token:
        token = args.token
        log("INFO", "Using direct token from command line")
    elif args.reset:
        clear_session(args.host, args.unique_id)
        log("INFO", "Session cleared. Next run will re-register.")
    else:
        token = load_session(args.host, args.unique_id)
        if token:
            log("OK", "Saved token found — no need to register again")
        else:
            log("INFO", "No valid token found. Starting registration process...")

    # If no token, perform registration and pairing
    if not token:
        result = register_device(args.host, args.serial, args.unique_id, args.vendor, use_https)
        token = result["token"]
        auth_code = result["auth_code"]

        print(f"\n  {C.BOLD}{C.YELLOW}╔══════════════════════════════════════════╗{C.RESET}")
        print(f"  {C.BOLD}{C.YELLOW}║  auth_code: {auth_code:<29}║{C.RESET}")
        print(f"  {C.BOLD}{C.YELLOW}╚══════════════════════════════════════════╝{C.RESET}")
        print(f"  {C.DIM}  ← Enter this code in the user panel{C.RESET}\n")
        input(f"  {C.CYAN}  [Press Enter after entering the code in the panel]{C.RESET} ")
        print()

        await wait_for_pairing(ws_url, token, origin)
        save_session(args.host, args.unique_id, token)
        log("INFO", "Waiting a moment for the server to activate the device...")
        await asyncio.sleep(1.5)

    # Active phase
    await run_active(ws_url, token, origin, args.interval, args.retries)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(f"\n\n  {C.YELLOW}⏹  Simulator stopped.{C.RESET}\n")