#!/usr/bin/env python3
"""
OpenClaw Watchdog — Setup Script
Run once to initialize the watchdog system in your workspace.

Usage:
  python3 setup.py --workspace /path/to/workspace --webhook "https://discord.com/api/webhooks/..." --user-id "123456789"

This will:
1. Create the watchdog directory structure
2. Generate config.json from your settings
3. Install the daemon_manager crontab entry
4. Start all 10 processes
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time


def run(cmd, capture=True, timeout=30):
    env = os.environ.copy()
    env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + env.get("PATH", "")
    try:
        r = subprocess.run(cmd, shell=True, capture_output=capture, text=True, timeout=timeout, env=env)
        return (r.stdout.strip() if r.stdout else ""), r.returncode
    except Exception as e:
        return str(e), 1


def get_openclaw_crons():
    out, code = run("openclaw cron list --json 2>/dev/null")
    if not out or code != 0:
        return []
    try:
        jobs = json.loads(out)
        if isinstance(jobs, dict):
            jobs = jobs.get("jobs", jobs.get("items", []))
        return [j.get("name", "") for j in jobs if j.get("enabled", True)]
    except Exception:
        return []


def get_system_crons():
    out, _ = run("crontab -l 2>/dev/null")
    if not out:
        return []
    entries = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "python" in line.lower() or "node" in line.lower():
            # Try to extract log path
            log_path = ""
            if ">>" in line:
                log_path = line.split(">>")[1].strip().split()[0]
            label = line.split("/")[-1].split(">>")[0].strip()[:40]
            entries.append({
                "label": label,
                "log_path": log_path,
                "max_stale_seconds": 900,
                "crontab_line": line,
            })
    return entries


def main():
    parser = argparse.ArgumentParser(description="OpenClaw Watchdog Setup")
    parser.add_argument("--workspace", required=True, help="Path to your OpenClaw workspace")
    parser.add_argument("--webhook", required=True, help="Discord webhook URL for #diagnostics")
    parser.add_argument("--user-id", required=True, help="Your Discord user ID (for urgent pings)")
    parser.add_argument("--auto-detect", action="store_true", help="Auto-detect cron jobs and OpenClaw crons")
    parser.add_argument("--browser-profiles", nargs="+", default=["openclaw"], help="Browser profiles to monitor")
    args = parser.parse_args()

    ws = os.path.expanduser(args.workspace)
    wdog_dir = os.path.join(ws, "watchdog")

    print(f"\n🐺 OpenClaw Watchdog Setup")
    print(f"   Workspace: {ws}")
    print(f"   Watchdog dir: {wdog_dir}")
    print()

    # Create directories
    for d in ["pids", "scanners", "fixers"]:
        os.makedirs(os.path.join(wdog_dir, d), exist_ok=True)
    print("✅ Directory structure created")

    # Auto-detect or use defaults
    system_crons = []
    openclaw_crons = []

    if args.auto_detect:
        print("\n🔍 Auto-detecting cron jobs...")
        system_crons = get_system_crons()
        print(f"   Found {len(system_crons)} system cron jobs")
        for sc in system_crons:
            print(f"     • {sc['label']}")

        openclaw_crons = get_openclaw_crons()
        print(f"   Found {len(openclaw_crons)} OpenClaw cron jobs")
        for oc in openclaw_crons:
            print(f"     • {oc}")
    else:
        print("ℹ️  Skipping auto-detect. Edit config.json manually to add your cron jobs.")

    # Generate config
    config = {
        "discord_webhook": args.webhook,
        "discord_user_id": args.user_id,
        "workspace": ws,
        "browser_profiles": args.browser_profiles,
        "system_cron_jobs": system_crons,
        "openclaw_cron_names": openclaw_crons,
        "fast_prompts": {},
        "max_consecutive_errors": 3,
        "max_timeout_seconds": 1800,
        "nuclear_threshold": 3,
        "nuclear_cooldown_seconds": 1800,
    }

    config_path = os.path.join(wdog_dir, "config.json")
    with open(config_path, "w") as f:
        json.dump(config, f, indent=2)
    print(f"✅ Config written to {config_path}")

    # Copy all Python scripts to watchdog dir
    script_dir = os.path.dirname(os.path.abspath(__file__))
    files_to_copy = {
        "shared.py": wdog_dir,
        "issue_queue.py": wdog_dir,
        "daemon_manager.py": wdog_dir,
        "scan1_system_crons.py": os.path.join(wdog_dir, "scanners"),
        "scan2_openclaw_crons.py": os.path.join(wdog_dir, "scanners"),
        "scan3_infra.py": os.path.join(wdog_dir, "scanners"),
        "scan4_process_health.py": os.path.join(wdog_dir, "scanners"),
        "scan5_issue_reporter.py": os.path.join(wdog_dir, "scanners"),
        "fix1_system_crons.py": os.path.join(wdog_dir, "fixers"),
        "fix2_openclaw_crons.py": os.path.join(wdog_dir, "fixers"),
        "fix3_infra.py": os.path.join(wdog_dir, "fixers"),
        "fix4_escalate.py": os.path.join(wdog_dir, "fixers"),
        "fix5_self_heal.py": os.path.join(wdog_dir, "fixers"),
    }

    import shutil
    copied = 0
    for fname, dest_dir in files_to_copy.items():
        src = os.path.join(script_dir, fname)
        if os.path.exists(src):
            os.makedirs(dest_dir, exist_ok=True)
            shutil.copy2(src, os.path.join(dest_dir, fname))
            copied += 1
    print(f"✅ Copied {copied} Python files")

    # Install daemon_manager crontab
    print("\n📋 Installing daemon_manager crontab entry...")
    cron_entry = f"*/2 * * * * /usr/bin/python3 {wdog_dir}/daemon_manager.py >> {wdog_dir}/daemon_manager.log 2>&1"

    current_crontab, _ = run("crontab -l 2>/dev/null")
    if "daemon_manager.py" not in current_crontab:
        new_crontab = current_crontab.rstrip() + "\n" + cron_entry + "\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".cron", delete=False) as f:
            f.write(new_crontab)
            tmpf = f.name
        run(f"crontab {tmpf}")
        os.unlink(tmpf)
        print(f"✅ Daemon manager crontab installed (every 2 min)")
    else:
        print("ℹ️  Daemon manager already in crontab")

    # Start all processes now
    print("\n🚀 Starting all watchdog processes...")
    run(f"python3 {wdog_dir}/daemon_manager.py", timeout=30)

    print(f"""
✅ Watchdog is live!

What's running:
  • 5 scanners: system crons, OpenClaw crons, gateway/browser, process health, Discord reporter
  • 5 fixers: system cron repair, OpenClaw cron recovery, infra restart, nuclear escalation, self-heal
  • 1 daemon manager: keeps all 10 alive (cron every 2 min)

Alerts go to: your Discord webhook
Urgent pings: <@{args.user_id}>

Next steps:
  1. Check {config_path} and add any cron jobs that weren't auto-detected
  2. Add fast_prompts for any cron jobs that tend to time out
  3. Run: ps aux | grep watchdog | grep -v grep
     to verify all processes are up

Logs: {wdog_dir}/*.log
""")


if __name__ == "__main__":
    main()
