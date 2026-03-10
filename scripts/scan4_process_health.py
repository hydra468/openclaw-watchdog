#!/usr/bin/env python3
"""
Scanner 4 — Process Health
Runs every 45s. Checks all scanner and fixer processes are alive.
If any die, raises an issue for fix5 (self-heal) or daemon_manager.
"""

import sys
import os
import time
import logging

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import run, WATCHDOG_DIR as WD
from issue_queue import raise_issue

SCAN_INTERVAL = 45
PID_DIR = os.path.join(WD, "pids")

# All processes to monitor (auto-built from directory structure)
def build_process_map():
    procs = {}
    for subdir, prefix in [("scanners", "scan"), ("fixers", "fix")]:
        d = os.path.join(WD, subdir)
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.endswith(".py") and f.startswith(prefix):
                name = f.replace(".py", "")
                procs[name] = os.path.join(d, f)
    return procs

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [S4-ProcHealth] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "scan4.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("s4")


def read_pid(name):
    pid_file = os.path.join(PID_DIR, f"{name}.pid")
    if not os.path.exists(pid_file):
        return None
    try:
        with open(pid_file) as f:
            return int(f.read().strip())
    except Exception:
        return None


def pid_alive(pid):
    if not pid:
        return False
    out, code = run(f"kill -0 {pid} 2>/dev/null")
    return code == 0


def is_running(script_path):
    script_name = os.path.basename(script_path)
    out, _ = run(f"pgrep -f '{script_name}' 2>/dev/null")
    return bool(out.strip())


def scan():
    procs = build_process_map()
    for name, script_path in procs.items():
        pid = read_pid(name)
        alive = pid_alive(pid) or is_running(script_path)

        if not alive:
            kind = "fixer" if name.startswith("fix") else "scanner"
            raise_issue(
                issue_type=f"{kind}_process_dead",
                target=name,
                details={"script": script_path, "last_pid": pid},
                severity="critical" if kind == "fixer" else "high",
            )
            log.warning(f"{kind} '{name}' is NOT running")
        else:
            log.debug(f"{name}: running ✅")


def main():
    log.info("Scanner 4 (process health) started")
    while True:
        try:
            scan()
        except Exception as e:
            log.error(f"Scan error: {e}")
        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    main()
