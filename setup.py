#!/usr/bin/env python3
"""
setup.py — Automatically run the initial CTFd setup for each instance.

Reads per-instance setup config (admin, ctf_name, mode, theme) from config.yaml
and POSTs to each instance's /setup endpoint.  Instances that are already
configured (setup wizard completed) are silently skipped.

The PRESET_ADMIN_TOKEN injected into each container means you get a working
API token immediately after setup — no need to log in to the web UI.

Usage:
    python3 setup.py                     # setup all instances
    python3 setup.py default spring      # setup specific instances only
    python3 setup.py --wait 120          # wait up to 120 s per instance
    python3 setup.py -c my.yaml          # custom config file
"""

import argparse
import re
import sys
import time
from pathlib import Path

import requests
import yaml

from secrets_util import SECRETS_FILENAME, build_instance_base_url, prepare_config

# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

def load_config(conf_path: Path) -> dict:
    data = yaml.safe_load(conf_path.read_text())
    if not data:
        print(f"Error: '{conf_path}' is empty.", file=sys.stderr)
        sys.exit(1)
    return data


def load_tokens(compose_path: Path) -> dict[str, str]:
    """Parse generated docker-compose.yaml and extract PRESET_ADMIN_TOKEN per instance.

    Returns a dict mapping instance name → token.
    """
    if not compose_path.is_file():
        return {}

    compose = yaml.safe_load(compose_path.read_text())
    if not compose or "services" not in compose:
        return {}

    tokens = {}
    for svc_name, svc in compose["services"].items():
        if not svc_name.startswith("ctfd-"):
            continue
        instance_name = svc_name[len("ctfd-"):]
        for env_entry in svc.get("environment", []):
            if env_entry.startswith("PRESET_ADMIN_TOKEN="):
                tokens[instance_name] = env_entry.split("=", 1)[1]
    return tokens


# ---------------------------------------------------------------------------
# CTFd interaction
# ---------------------------------------------------------------------------

def wait_for_instance(url: str, timeout: int) -> bool:
    """Block until the CTFd instance responds, or *timeout* seconds elapse."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = requests.get(url, timeout=5, allow_redirects=True)
            if resp.status_code < 500:
                return True
        except requests.ConnectionError:
            pass
        except requests.Timeout:
            pass
        time.sleep(2)
    return False


def is_setup_needed(session: requests.Session, setup_url: str) -> bool:
    """Return True if the instance still shows the setup wizard."""
    resp = session.get(setup_url, allow_redirects=False)
    # 200 = setup page is shown (not yet configured)
    # 302 = already configured (redirects to index/login)
    return resp.status_code == 200


def extract_nonce(session: requests.Session, setup_url: str) -> str | None:
    """GET the setup page and extract the CSRF nonce from the HTML form."""
    resp = session.get(setup_url)
    if resp.status_code != 200:
        return None

    # CTFd renders: <input ... name="nonce" value="<hex>">
    match = re.search(r'name=["\']nonce["\']\s+value=["\']([^"\']+)["\']', resp.text)
    if match:
        return match.group(1)

    # Alternative ordering: value before name
    match = re.search(r'value=["\']([0-9a-f]{64})["\']', resp.text)
    if match:
        return match.group(1)

    return None


def setup_instance(
    base_url: str,
    setup_cfg: dict,
    instance_name: str,
    token: str | None,
    timeout: int,
) -> bool:
    """Run the one-time CTFd setup wizard via HTTP POST."""
    setup_url = base_url.rstrip("/") + "/setup"

    # --- Wait for readiness ---
    print(f"  ⏳ {instance_name}: waiting for {base_url} ...")
    if not wait_for_instance(base_url, timeout):
        print(f"  ✘ {instance_name}: timed out after {timeout}s", file=sys.stderr)
        return False

    # --- Check if setup is needed ---
    session = requests.Session()
    if not is_setup_needed(session, setup_url):
        print(f"  ⏭  {instance_name}: already configured (skipping)")
        if token:
            print(f"     API token: {token}")
        return True

    # --- Grab the CSRF nonce ---
    nonce = extract_nonce(session, setup_url)
    if nonce is None:
        print(f"  ✘ {instance_name}: could not extract CSRF nonce", file=sys.stderr)
        return False

    # --- Build form payload ---
    admin = setup_cfg.get("admin", {})
    payload = {
        "ctf_name": setup_cfg.get("ctf_name", instance_name),
        "ctf_description": setup_cfg.get("ctf_description", ""),
        "user_mode": setup_cfg.get("mode", "users"),
        "name": admin.get("name", "admin"),
        "email": admin.get("email", "admin@ctf.local"),
        "password": admin["password"],
        "ctf_theme": setup_cfg.get("theme", "core-beta"),
        "nonce": nonce,
    }

    # --- POST ---
    resp = session.post(setup_url, data=payload, allow_redirects=False)

    if resp.status_code in (200, 302):
        print(f"  ✔ {instance_name}: setup complete "
              f"(name={payload['ctf_name']!r}, admin={payload['name']!r})")
        if token:
            print(f"     API token: {token}")
        return True

    print(f"  ✘ {instance_name}: setup failed (HTTP {resp.status_code})", file=sys.stderr)
    if resp.text:
        # Try to extract error messages from CTFd's response
        errors = re.findall(r'class="alert-danger[^"]*"[^>]*>([^<]+)<', resp.text)
        for err in errors:
            print(f"    → {err.strip()}", file=sys.stderr)
    return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Auto-configure CTFd instances from config.yaml."
    )
    parser.add_argument(
        "instances", nargs="*",
        help="Instance names to set up (default: all)",
    )
    parser.add_argument(
        "-c", "--config", default="config.yaml",
        help="Config file (default: config.yaml)",
    )
    parser.add_argument(
        "--compose", default="docker-compose.yaml",
        help="Generated compose file to read tokens from (default: docker-compose.yaml)",
    )
    parser.add_argument(
        "--wait", type=int, default=60,
        help="Seconds to wait for each instance to become ready (default: 60)",
    )
    parser.add_argument(
        "--secrets", default=SECRETS_FILENAME,
        help=f"Secrets file (default: {SECRETS_FILENAME})",
    )
    args = parser.parse_args()

    conf_path = Path(args.config)
    if not conf_path.is_file():
        print(f"Error: Config file '{conf_path}' not found.", file=sys.stderr)
        sys.exit(1)

    secrets_path = Path(args.secrets)
    if not secrets_path.is_file():
        print(
            f"Error: '{secrets_path}' not found. Run ./generate_compose.py first.",
            file=sys.stderr,
        )
        sys.exit(1)

    data = prepare_config(load_config(conf_path), secrets_path, write=False)
    general = data.get("general", {})
    base = general.get("base", "ctfd")
    instances = data.get("instances", [])

    # Load tokens from the generated docker-compose.yaml
    tokens = load_tokens(Path(args.compose))

    # Filter instances if names given on CLI
    if args.instances:
        target_names = set(args.instances)
        instances = [i for i in instances if i["name"] in target_names]
        missing = target_names - {i["name"] for i in instances}
        if missing:
            print(
                f"Warning: unknown instance(s): {', '.join(sorted(missing))}",
                file=sys.stderr,
            )

    # Only setup instances that have a 'setup' block
    setup_instances = [i for i in instances if "setup" in i]
    skipped = len(instances) - len(setup_instances)

    if not setup_instances:
        print("No instances with 'setup' config found.")
        return

    if skipped:
        print(f"  ({skipped} instance(s) without 'setup' block — skipped)\n")

    print(f"==> Setting up {len(setup_instances)} instance(s) ...\n")

    ok = 0
    for inst in setup_instances:
        name = inst["name"]
        base_url = build_instance_base_url(inst["port"], inst, base)
        token = tokens.get(name)

        if setup_instance(base_url, inst["setup"], name, token, timeout=args.wait):
            ok += 1

    print(f"\n==> {ok}/{len(setup_instances)} instance(s) configured successfully.")
    if ok < len(setup_instances):
        sys.exit(1)


if __name__ == "__main__":
    main()
