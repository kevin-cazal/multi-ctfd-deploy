#!/usr/bin/env python3
"""
deploy_challenges.py — Deploy CTFd challenges using ctfcli.

Clones a challenge repository (or uses a local directory), discovers all
challenge.yml files, and installs them to CTFd instances using ctfcli's
``ctf challenge install`` command.

The admin API token is read from the generated docker-compose.yaml
(PRESET_ADMIN_TOKEN).

Usage:
    # Deploy from a git repo to all running instances
    python3 deploy_challenges.py https://github.com/Manta-Epitech-Academy/spring_camp_ctf_challenges.git

    # Deploy to a specific instance only
    python3 deploy_challenges.py ./my-challenges --instance default

    # Subdirectory within repo that contains the challenges
    python3 deploy_challenges.py https://... --subdir challenges

    # Use --force to re-sync already existing challenges
    python3 deploy_challenges.py https://... --force

    # Wait longer for instances to be ready
    python3 deploy_challenges.py https://... --wait 120

Requires:
    pip install ctfcli
    (installed in .venv by default)
"""

from __future__ import annotations

import argparse
import configparser
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests
import yaml

from secrets_util import build_instance_base_url

# ---------------------------------------------------------------------------
# Resolve ctfcli binary
# ---------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
VENV_CTF = SCRIPT_DIR / ".venv" / "bin" / "ctf"

def _find_ctf_bin() -> str:
    """Return the path to the ``ctf`` binary."""
    if VENV_CTF.is_file():
        return str(VENV_CTF)
    # Fall back to PATH
    ctf = shutil.which("ctf")
    if ctf:
        return ctf
    print("Error: ctfcli not found. Install it with:\n"
          "  pip install ctfcli\n"
          "  # or create a venv:  python3 -m venv .venv && .venv/bin/pip install ctfcli",
          file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

def load_config(conf_path: Path) -> dict:
    data = yaml.safe_load(conf_path.read_text())
    if not data:
        print(f"Error: '{conf_path}' is empty.", file=sys.stderr)
        sys.exit(1)
    return data


def load_tokens(compose_path: Path) -> dict[str, str]:
    """Extract PRESET_ADMIN_TOKEN per instance from docker-compose.yaml."""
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
        for env in svc.get("environment", []):
            if env.startswith("PRESET_ADMIN_TOKEN="):
                tokens[instance_name] = env.split("=", 1)[1]
    return tokens


# ---------------------------------------------------------------------------
# ctfcli project setup
# ---------------------------------------------------------------------------

def create_ctfcli_project(work_dir: Path, url: str, token: str) -> None:
    """Create a minimal .ctf/config so ctfcli can operate from *work_dir*."""
    ctf_dir = work_dir / ".ctf"
    ctf_dir.mkdir(parents=True, exist_ok=True)

    config = configparser.ConfigParser()
    config.optionxform = str  # preserve case
    config["config"] = {
        "url": url,
        "access_token": token,
    }
    config["challenges"] = {}

    with open(ctf_dir / "config", "w") as f:
        config.write(f)


# ---------------------------------------------------------------------------
# Challenge discovery
# ---------------------------------------------------------------------------

def find_challenge_ymls(root: Path) -> list[Path]:
    """Find all challenge.yml files under *root*, sorted by path."""
    return sorted(root.rglob("challenge.yml"))


# ---------------------------------------------------------------------------
# Instance readiness
# ---------------------------------------------------------------------------

def wait_for_instance(base_url: str, timeout: int) -> bool:
    """Block until the CTFd instance responds (non-5xx)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(f"{base_url}/api/v1/challenges", timeout=5,
                             allow_redirects=True)
            if r.status_code < 500:
                return True
        except (requests.ConnectionError, requests.Timeout):
            pass
        time.sleep(2)
    return False


def _api_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Token {token}",
        "Content-Type": "application/json",
    }


def _challenge_id_by_name(base_url: str, token: str, name: str) -> int | None:
    r = requests.get(
        f"{base_url}/api/v1/challenges",
        headers=_api_headers(token),
        timeout=30,
    )
    r.raise_for_status()
    for ch in r.json().get("data") or []:
        if ch.get("name") == name:
            return ch["id"]
    return None


def _list_challenge_file_ids(base_url: str, token: str, challenge_id: int) -> list[int]:
    r = requests.get(
        f"{base_url}/api/v1/files?type=challenge",
        headers=_api_headers(token),
        timeout=30,
    )
    r.raise_for_status()
    return [
        f["id"]
        for f in r.json().get("data") or []
        if f.get("challenge_id") == challenge_id
    ]


def _upload_file_at_location(
    base_url: str,
    token: str,
    *,
    challenge_id: int,
    local_path: Path,
    location: str,
) -> None:
    with local_path.open("rb") as fh:
        r = requests.post(
            f"{base_url}/api/v1/files",
            headers={"Authorization": f"Token {token}"},
            files={"file": (local_path.name, fh)},
            data={
                "challenge_id": challenge_id,
                "type": "challenge",
                "location": location,
            },
            timeout=120,
        )
    r.raise_for_status()


def sync_predictable_files(
    base_url: str,
    token: str,
    yml_path: Path,
) -> list[str]:
    """
    Upload challenge files at location {slug}/{filename} so /files/{slug}/{filename} is stable.
    Removes prior challenge file records first (e.g. random-path uploads from older deploys).
    """
    spec = yaml.safe_load(yml_path.read_text(encoding="utf-8")) or {}
    files = spec.get("files") or []
    if not files:
        return []

    slug = yml_path.parent.name
    name = spec.get("name")
    if not name:
        return []

    challenge_id = _challenge_id_by_name(base_url, token, name)
    if challenge_id is None:
        print(f"      ⚠ files: challenge '{name}' not found on server")
        return []

    for file_id in _list_challenge_file_ids(base_url, token, challenge_id):
        requests.delete(
            f"{base_url}/api/v1/files/{file_id}",
            headers=_api_headers(token),
            timeout=30,
        ).raise_for_status()

    uploaded: list[str] = []
    for filename in files:
        local_path = yml_path.parent / filename
        if not local_path.is_file():
            print(f"      ⚠ files: missing {local_path}")
            continue
        location = f"{slug}/{filename}"
        _upload_file_at_location(
            base_url,
            token,
            challenge_id=challenge_id,
            local_path=local_path,
            location=location,
        )
        uploaded.append(location)

    return uploaded


def verify_token(base_url: str, token: str) -> str | None:
    """Check that the API token works. Returns admin name or None."""
    url = f"{base_url}/api/v1/users/me"
    try:
        r = requests.get(
            url,
            headers={"Authorization": f"Token {token}",
                     "Content-Type": "application/json"},
            timeout=10,
            allow_redirects=False,
        )
        if r.ok:
            return r.json().get("data", {}).get("name")
        print(
            f"  ✘ API {r.status_code} on {url} — "
            "check APPLICATION_ROOT in config.yaml matches the running container "
            "(grep APPLICATION_ROOT docker-compose.yaml), then "
            "python3 generate_compose.py && docker compose up -d --force-recreate",
            file=sys.stderr,
        )
    except requests.RequestException as exc:
        print(f"  ✘ API request failed for {url}: {exc}", file=sys.stderr)
    return None


# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------

def clone_or_pull(repo_url: str, dest: Path) -> None:
    """Clone the repo, or pull if it already exists."""
    if (dest / ".git").is_dir():
        print(f"  Pulling {repo_url} ...")
        subprocess.run(["git", "-C", str(dest), "pull", "--ff-only"],
                       check=True, capture_output=True)
    else:
        print(f"  Cloning {repo_url} ...")
        subprocess.run(["git", "clone", "--depth", "1", repo_url, str(dest)],
                       check=True, capture_output=True)


# ---------------------------------------------------------------------------
# Deploy
# ---------------------------------------------------------------------------

def deploy_to_instance(
    ctf_bin: str,
    challenge_ymls: list[Path],
    instance_name: str,
    base_url: str,
    token: str,
    timeout: int,
    force: bool = False,
) -> int:
    """Install challenges to a single CTFd instance. Returns success count."""
    print(f"\n── {instance_name} ({base_url}) ──")

    # Wait for instance
    print(f"  ⏳ Waiting for instance ...")
    if not wait_for_instance(base_url, timeout):
        print(f"  ✘ Timed out after {timeout}s")
        return 0

    # Verify token
    admin_name = verify_token(base_url, token)
    if not admin_name:
        print(f"  ✘ API token rejected. Has setup.py been run for this instance?")
        return 0
    print(f"  ✔ Authenticated as '{admin_name}'")

    # Create a temporary ctfcli project directory
    work_dir = Path(tempfile.mkdtemp(prefix=f"ctfcli-{instance_name}-"))
    create_ctfcli_project(work_dir, base_url, token)

    ok = 0
    for yml in challenge_ymls:
        challenge_name = yml.parent.name
        abs_yml = str(yml.resolve())

        cmd = [ctf_bin, "challenge", "install", abs_yml, "--ignore", "files"]
        if force:
            cmd.append("--force")

        try:
            result = subprocess.run(
                cmd,
                cwd=str(work_dir),
                capture_output=True,
                text=True,
                timeout=120,
            )

            # ctfcli outputs to stderr via click
            output = (result.stdout + result.stderr).strip()

            if result.returncode == 0:
                print(f"    ✔ {challenge_name}")
                try:
                    locations = sync_predictable_files(base_url, token, yml)
                    for loc in locations:
                        print(f"      ↳ /files/{loc}")
                except requests.RequestException as exc:
                    print(f"      ✘ files: {exc}")
                    continue
                ok += 1
            else:
                # Check if it's a duplicate error (still a partial success)
                if "already existing challenge" in output.lower() and not force:
                    print(f"    ⏭  {challenge_name} (already exists, use --force to re-sync)")
                    ok += 1  # Not a failure, just skipped
                else:
                    print(f"    ✘ {challenge_name}: {output}")
        except subprocess.TimeoutExpired:
            print(f"    ✘ {challenge_name}: timed out (120s)")
        except Exception as e:
            print(f"    ✘ {challenge_name}: {e}")

    # Cleanup
    shutil.rmtree(work_dir, ignore_errors=True)

    print(f"  => {ok}/{len(challenge_ymls)} challenge(s) deployed")
    return ok


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Deploy ctfcli-compatible challenges to CTFd instances."
    )
    parser.add_argument(
        "source",
        help="Git repo URL or local directory containing challenges",
    )
    parser.add_argument(
        "--instance", "-i", action="append", dest="instances",
        help="Instance name(s) to deploy to (default: all)",
    )
    parser.add_argument(
        "--subdir", "-s", default=None,
        help="Subdirectory within the source that contains challenge folders",
    )
    parser.add_argument(
        "--no-clone", action="store_true",
        help="Treat source as a local directory (skip git clone)",
    )
    parser.add_argument(
        "--force", "-f", action="store_true",
        help="Re-sync challenges that already exist on the instance",
    )
    parser.add_argument(
        "--wait", type=int, default=60,
        help="Seconds to wait for each instance to become ready (default: 60)",
    )
    parser.add_argument(
        "-c", "--config", default="config.yaml",
        help="Config file (default: config.yaml)",
    )
    args = parser.parse_args()

    ctf_bin = _find_ctf_bin()
    print(f"Using ctfcli: {ctf_bin}")

    # --- Load project config ---
    conf_path = Path(args.config)
    if not conf_path.is_file():
        print(f"Error: Config file '{conf_path}' not found.", file=sys.stderr)
        sys.exit(1)

    data = load_config(conf_path)
    general = data.get("general", {})
    base = general.get("base", "ctfd")
    instances = data.get("instances", [])

    # --- Load tokens from docker-compose.yaml ---
    compose_path = conf_path.parent / "docker-compose.yaml"
    tokens = load_tokens(compose_path)
    if not tokens:
        print("Error: No PRESET_ADMIN_TOKEN found in docker-compose.yaml.\n"
              "       Run 'python3 generate_compose.py' first.", file=sys.stderr)
        sys.exit(1)

    # --- Filter instances ---
    if args.instances:
        target_names = set(args.instances)
        instances = [i for i in instances if i["name"] in target_names]
        missing = target_names - {i["name"] for i in instances}
        if missing:
            print(f"Warning: unknown instance(s): {', '.join(sorted(missing))}",
                  file=sys.stderr)
    if not instances:
        print("No instances to deploy to.")
        return

    # --- Get challenge source ---
    cleanup_dir = None
    if args.no_clone or Path(args.source).is_dir():
        challenge_root = Path(args.source)
    else:
        cleanup_dir = tempfile.mkdtemp(prefix="ctfd-challenges-")
        challenge_root = Path(cleanup_dir)
        try:
            clone_or_pull(args.source, challenge_root)
        except subprocess.CalledProcessError as e:
            print(f"Error cloning repo: {e.stderr}", file=sys.stderr)
            shutil.rmtree(cleanup_dir, ignore_errors=True)
            sys.exit(1)

    # --- Resolve subdir ---
    if args.subdir:
        challenge_root = challenge_root / args.subdir

    if not challenge_root.is_dir():
        print(f"Error: Challenge directory '{challenge_root}' not found.", file=sys.stderr)
        if cleanup_dir:
            shutil.rmtree(cleanup_dir, ignore_errors=True)
        sys.exit(1)

    # --- Discover challenges ---
    challenge_ymls = find_challenge_ymls(challenge_root)
    if not challenge_ymls:
        print(f"No challenge.yml files found under {challenge_root}")
        if cleanup_dir:
            shutil.rmtree(cleanup_dir, ignore_errors=True)
        return

    print(f"==> Found {len(challenge_ymls)} challenge(s) in {challenge_root}\n")
    for yml in challenge_ymls:
        rel = yml.parent.relative_to(challenge_root)
        print(f"    {rel}/")

    # --- Deploy to each instance ---
    total_ok = 0
    total_expected = len(instances) * len(challenge_ymls)

    for inst in instances:
        name = inst["name"]
        base_url = build_instance_base_url(inst["port"], inst, base)
        token = tokens.get(name)

        if not token:
            print(f"\n  ✘ {name}: no API token found in docker-compose.yaml (skipping)")
            continue

        ok = deploy_to_instance(
            ctf_bin=ctf_bin,
            challenge_ymls=challenge_ymls,
            instance_name=name,
            base_url=base_url,
            token=token,
            timeout=args.wait,
            force=args.force,
        )
        total_ok += ok

    print(f"\n==> Done: {total_ok}/{total_expected} total deployments.")

    # --- Cleanup ---
    if cleanup_dir:
        shutil.rmtree(cleanup_dir, ignore_errors=True)

    if total_ok < total_expected:
        sys.exit(1)


if __name__ == "__main__":
    main()
