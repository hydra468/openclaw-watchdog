#!/usr/bin/env python3
"""
Shared utilities for all watchdog scanners and fixers.
Loads config from config.json in the watchdog directory.
"""

import json
import os
import subprocess
import time
import tempfile
from datetime import datetime, timezone
from urllib.request import urlopen, Request

# ─── Auto-detect paths ───────────────────────────────────────────────────────
WATCHDOG_DIR = os.path.dirname(os.path.abspath(__file__))
# If we're in scanners/ or fixers/, go up one level
if os.path.basename(WATCHDOG_DIR) in ("scanners", "fixers"):
    WATCHDOG_DIR = os.path.dirname(WATCHDOG_DIR)

CONFIG_FILE = os.path.join(WATCHDOG_DIR, "config.json")
STATE_FILE = os.path.join(WATCHDOG_DIR, "watchdog_state.json")

# ─── Load config ──────────────────────────────────────────────────────────────
def load_config():
    if not os.path.exists(CONFIG_FILE):
        return {}
    with open(CONFIG_FILE) as f:
        return json.load(f)

_config = load_config()

DIAGNOSTICS_WEBHOOK = _config.get("discord_webhook", "")
USER_ID = _config.get("discord_user_id", "")
WS = _config.get("workspace", os.path.dirname(WATCHDOG_DIR))
MAX_CONSECUTIVE_ERRORS = _config.get("max_consecutive_errors", 3)

# System cron jobs: list of {label, log_path, max_stale_seconds, crontab_line}
SYSTEM_CRON_JOBS = []
for entry in _config.get("system_cron_jobs", []):
    SYSTEM_CRON_JOBS.append((
        entry["label"],
        entry["log_path"],
        entry["max_stale_seconds"],
        entry["crontab_line"],
    ))

# Watchdog's own crontab entry
WATCHDOG_CRON_ENTRIES = [
    f"*/2 * * * * /usr/bin/python3 {WATCHDOG_DIR}/daemon_manager.py >> {WATCHDOG_DIR}/daemon_manager.log 2>&1",
]

# OpenClaw cron names to monitor
OPENCLAW_CRON_NAMES = _config.get("openclaw_cron_names", [])

# Browser profiles to check
BROWSER_PROFILES = _config.get("browser_profiles", ["openclaw"])

# Fast prompts for timeout recovery
FAST_PROMPTS = _config.get("fast_prompts", {})

# Nuclear settings
NUCLEAR_THRESHOLD = _config.get("nuclear_threshold", 3)
NUCLEAR_COOLDOWN = _config.get("nuclear_cooldown_seconds", 1800)
MAX_TIMEOUT_SECONDS = _config.get("max_timeout_seconds", 1800)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def now_ts():
    return int(time.time())


def run(cmd, capture=True, timeout=30):
    env = os.environ.copy()
    env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + env.get("PATH", "")
    try:
        r = subprocess.run(cmd, shell=True, capture_output=capture, text=True,
                           timeout=timeout, env=env)
        return (r.stdout.strip() if r.stdout else ""), r.returncode
    except subprocess.TimeoutExpired:
        return "TIMEOUT", 1
    except Exception as e:
        return str(e), 1


def send_discord(message, urgent=False, webhook=None):
    wh = webhook or DIAGNOSTICS_WEBHOOK
    if not wh:
        return
    content = f"<@{USER_ID}> {message}" if (urgent and USER_ID) else message
    payload = json.dumps({"content": content[:2000]}).encode()
    req = Request(
        wh, data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "Watchdog/1.0"},
        method="POST",
    )
    try:
        urlopen(req, timeout=10)
    except Exception as e:
        code = getattr(e, "code", None)
        if code == 204:
            return
        print(f"[shared] Discord post failed: {e}")


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_state(state):
    os.makedirs(WATCHDOG_DIR, exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def check_log_staleness(label, log_path, max_stale_sec):
    if not os.path.exists(log_path):
        return False, -1
    age = now_ts() - int(os.path.getmtime(log_path))
    return age <= max_stale_sec, age


def get_openclaw_crons():
    out, code = run("openclaw cron list --json 2>/dev/null")
    if not out or code != 0:
        return []
    try:
        jobs = json.loads(out)
        if isinstance(jobs, dict):
            jobs = jobs.get("jobs", jobs.get("items", []))
        return jobs if isinstance(jobs, list) else []
    except Exception:
        return []


def fix_openclaw_cron(job_id, job_name):
    run(f"openclaw cron disable {job_id} 2>/dev/null", capture=False)
    time.sleep(1)
    run(f"openclaw cron enable {job_id} 2>/dev/null", capture=False)


def check_gateway():
    out, _ = run("openclaw gateway status 2>/dev/null")
    return "running" in out.lower()


def restart_gateway():
    run("openclaw gateway restart 2>/dev/null", capture=False)
    time.sleep(6)
    return check_gateway()


def check_browser(profile="openclaw"):
    out, _ = run(f"openclaw browser status --profile {profile} 2>/dev/null")
    return "running: true" in out or "running:true" in out.replace(" ", "")


def restart_browser(profile="openclaw"):
    run(f"openclaw browser stop --profile {profile} 2>/dev/null", capture=False)
    time.sleep(2)
    run(f"openclaw browser start --profile {profile} 2>/dev/null", capture=False)
    time.sleep(6)
    return check_browser(profile)


def get_current_crontab():
    out, _ = run("crontab -l 2>/dev/null")
    return out


def restore_crontab_entry(entry):
    current = get_current_crontab()
    if entry.strip() in current:
        return False
    new_crontab = current.rstrip() + "\n" + entry + "\n"
    with tempfile.NamedTemporaryFile(mode="w", suffix=".cron", delete=False) as f:
        f.write(new_crontab)
        fname = f.name
    run(f"crontab {fname}")
    os.unlink(fname)
    return True


def reinstall_full_crontab():
    """Nuclear: reinstall all system cron entries + watchdog daemon from config."""
    lines = [entry[3] for entry in SYSTEM_CRON_JOBS]  # crontab_line from each tuple
    lines.extend(WATCHDOG_CRON_ENTRIES)
    full = "\n".join(lines) + "\n"
    with tempfile.NamedTemporaryFile(mode="w", suffix=".cron", delete=False) as f:
        f.write(full)
        fname = f.name
    run(f"crontab {fname}")
    os.unlink(fname)
