#!/usr/bin/env python3
"""
Fixer 5 — Self Healing
Reacts to scanner4 raising 'scanner_process_dead' / 'fixer_process_dead' issues.
Reactive only — daemon_manager handles proactive process starts.
"""

import sys
import os
import subprocess
import time
import logging

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PID_DIR = os.path.join(WATCHDOG_DIR, "pids")

sys.path.insert(0, WATCHDOG_DIR)
from shared import send_discord, run, WATCHDOG_DIR as WD
from issue_queue import get_open_issues, mark_fixing, mark_resolved, mark_failed

FIX_INTERVAL = 20

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [F5-SelfHeal] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "fix5.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("f5")

os.makedirs(PID_DIR, exist_ok=True)


def write_pid(name, pid):
    with open(os.path.join(PID_DIR, f"{name}.pid"), "w") as f:
        f.write(str(pid))


def is_running(script_path):
    out, _ = run(f"pgrep -f '{script_path}' 2>/dev/null")
    return bool(out.strip())


def start_process(name, script):
    log_file = os.path.join(WD, f"{name.split('_')[0]}.log")
    with open(log_file, "a") as lf:
        proc = subprocess.Popen(
            ["/usr/bin/python3", script],
            stdout=lf, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    write_pid(name, proc.pid)
    return proc.pid


def fix_dead_process(issue):
    name = issue["target"]
    script = issue["details"].get("script", "")

    if not script or not os.path.exists(script):
        mark_failed(issue["id"], f"script not found: {script}")
        return

    if is_running(script):
        mark_resolved(issue["id"], "already running — race condition")
        return

    mark_fixing(issue["id"])
    try:
        pid = start_process(name, script)
        mark_resolved(issue["id"], f"restarted (pid={pid})")
        send_discord(f"🔧 **[F5] Restarted**\n**Process:** `{name}`\n**PID:** {pid}")
    except Exception as e:
        mark_failed(issue["id"], str(e))
        send_discord(f"❌ **[F5] Couldn't restart `{name}`**: {e}", urgent=True)


def main():
    log.info("Fixer 5 (self-heal) started — reactive only")
    while True:
        try:
            for issue in get_open_issues("scanner_process_dead"):
                fix_dead_process(issue)
            for issue in get_open_issues("fixer_process_dead"):
                fix_dead_process(issue)
        except Exception as e:
            log.error(f"Self-heal error: {e}")
        time.sleep(FIX_INTERVAL)


if __name__ == "__main__":
    main()
