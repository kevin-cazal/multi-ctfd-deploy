#!/usr/bin/env python3
"""Smoke-test flag submission (CSRF + session) for a CTFd instance. No CTFd code changes."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import requests

LOG_PATH = Path("/home/kc/Work/CTFD_2nde/.cursor/debug-3d6bd8.log")
SESSION_ID = "3d6bd8"


def log(message: str, data: dict, run_id: str = "verify") -> None:
    entry = {
        "sessionId": SESSION_ID,
        "runId": run_id,
        "hypothesisId": "verify",
        "location": "verify_submit.py",
        "message": message,
        "data": data,
        "timestamp": int(time.time() * 1000),
    }
    try:
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def get_nonce(session: requests.Session, base: str, path: str) -> str | None:
    r = session.get(f"{base}{path}")
    m = re.search(r'name="nonce"[^>]*value="([^"]+)"', r.text)
    return m.group(1) if m else None


def get_csrf(session: requests.Session, base: str) -> str | None:
    r = session.get(f"{base}/challenges")
    m = re.search(r"'csrfNonce':\s*\"([^\"]+)\"", r.text)
    return m.group(1) if m else None


def main() -> int:
    p = argparse.ArgumentParser(description="Verify CTFd flag submit works for a player session.")
    p.add_argument(
        "--base-url",
        default="http://localhost:9001",
        help="Instance base URL (default: june26 on :9001 at APPLICATION_ROOT=/)",
    )
    p.add_argument("--user", default="admin")
    p.add_argument("--password", default="changeme123")
    p.add_argument("--challenge-id", type=int, default=7)
    args = p.parse_args()

    base = args.base_url.rstrip("/")
    s = requests.Session()

    nonce = get_nonce(s, base, "/login")
    if not nonce:
        print("FAIL: could not read login nonce", file=sys.stderr)
        log("login_nonce_missing", {"base": base})
        return 1

    login = s.post(
        f"{base}/login",
        data={"name": args.user, "password": args.password, "nonce": nonce},
        allow_redirects=True,
    )
    me = s.get(f"{base}/api/v1/users/me", headers={"Accept": "application/json"})
    if me.status_code != 200:
        print(f"FAIL: login failed (users/me {me.status_code})", file=sys.stderr)
        log("login_failed", {"status": me.status_code})
        return 1

    csrf = get_csrf(s, base)
    if not csrf:
        print("FAIL: csrfNonce not found on /challenges (wrong URL or not logged in?)", file=sys.stderr)
        log("csrf_missing", {"base": base})
        return 1

    no_csrf = s.post(
        f"{base}/api/v1/challenges/attempt",
        json={"challenge_id": args.challenge_id, "submission": "verify_probe"},
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with_csrf = s.post(
        f"{base}/api/v1/challenges/attempt",
        json={"challenge_id": args.challenge_id, "submission": "verify_probe"},
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "CSRF-Token": csrf,
        },
    )

    no_data = no_csrf.json() if no_csrf.headers.get("content-type", "").startswith("application/json") else {}
    with_data = with_csrf.json() if with_csrf.headers.get("content-type", "").startswith("application/json") else {}

    log(
        "submit_compare",
        {
            "without_csrf_status": no_csrf.status_code,
            "without_csrf_has_data": bool(no_data.get("data")),
            "with_csrf_status": with_csrf.status_code,
            "with_csrf_status_field": (with_data.get("data") or {}).get("status"),
        },
    )

    if with_csrf.status_code != 200 or not with_data.get("data"):
        print(
            f"FAIL: submit with CSRF returned {with_csrf.status_code} {with_csrf.text[:200]}",
            file=sys.stderr,
        )
        return 1

    if no_csrf.status_code == 200 and no_data.get("data"):
        print("WARN: submit without CSRF unexpectedly succeeded", file=sys.stderr)

    status = with_data["data"].get("status")
    print(f"OK: logged in as {args.user!r}, CSRF submit HTTP 200, data.status={status!r}")
    print(f"    Use this URL in the browser: {base}/challenges")
    print("    Stay on the same host (localhost vs 127.0.0.1) after login; refresh once.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
