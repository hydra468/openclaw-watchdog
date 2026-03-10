#!/usr/bin/env python3
"""
Daemon Manager — runs every 2 min via crontab.
Single instance enforced via lock file.
Kills duplicates, starts dead processes, stays clean.
"""

import sys
import os
import subprocess
import time
import fcntl
import logging

WATCHDOG_DIR = os.path.dirname(os.path.abspath(__file__))
PID_DIR = os.path.join(WATCHDOG_DIR, "pids")
LOCK_FILE = os.path.join(WATCHDOG_DIR, "daemon_manager.lock")

sys.path.insert(0, WATCHDOG_DIR)
from shared import send_discord, run

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [DaemonMgr] %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(WATCHDOG_DIR, "daemon_manager.log")),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("daemon_mgr")

os.makedirs(PID_DIR, exist_ok=True)

ALL_PROCESSES = {
    "scan1_system_crons":   os.path.join(WATCHDOG_DIR, "scanners", "scan1_system_crons.py"),
    "scan2_openclaw_crons": os.path.join(WATCHDOG_DIR, "scanners", "scan2_openclaw_crons.py"),
    "scan3_infra":          os.path.join(WATCHDOG_DIR, "scanners", "scan3_infra.py"),
    "scan4_process_health": os.path.join(WATCHDOG_DIR, "scanners", "scan4_process_health.py"),
    "scan5_issue_reporter": os.path.join(WATCHDOG_DIR, "scanners", "scan5_issue_reporter.py"),
    "fix1_system_crons":    os.path.join(WATCHDOG_DIR, "fixers", "fix1_system_crons.py"),
    "fix2_openclaw_crons":  os.path.join(WATCHDOG_DIR, "fixers", "fix2_openclaw_crons.py"),
    "fix3_infra":           os.path.join(WATCHDOG_DIR, "fixers", "fix3_infra.py"),
    "fix4_escalate":        os.path.join(WATCHDOG_DIR, "fixers", "fix4_escalate.py"),
    "fix5_self_heal":       os.path.join(WATCHDOG_DIR, "fixers", "fix5_self_heal.py"),
}

LOG_MAP = {}
for name in ALL_PROCESSES:
    prefix = name.split("_")[0]
    LOG_MAP[name] = os.path.join(WATCHDOG_DIR, f"{prefix}.log")


def acquire_lock():
    lock_fd = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock_fd
    except OSError:
        log.info("Another daemon_manager is running — exiting")
        sys.exit(0)


def get_pids(script_path):
    out, _ = run(f"pgrep -f '{script_path}' 2>/dev/null")
    return [p.strip() for p in out.strip().splitlines() if p.strip()]


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def write_pid(name, pid):
    with open(os.path.join(PID_DIR, f"{name}.pid"), "w") as f:
        f.write(str(pid))


def kill_duplicates(name, script_path):
    pids = get_pids(script_path)
    if len(pids) <= 1:
        return 0
    pids_sorted = sorted(pids, key=lambda p: int(p))
    to_kill = pids_sorted[:-1]
    for pid in to_kill:
        run(f"kill -9 {pid} 2>/dev/null")
    log.warning(f"Killed {len(to_kill)} duplicate(s) of {name}")
    return len(to_kill)


def start(name, script):
    log_file = LOG_MAP.get(name, os.path.join(WATCHDOG_DIR, f"{name}.log"))
    with open(log_file, "a") as lf:
        proc = subprocess.Popen(
            ["/usr/bin/python3", script],
            stdout=lf, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    write_pid(name, proc.pid)
    return proc.pid


def main():
    lock_fd = acquire_lock()
    log.info("=== Daemon Manager running ===")

    started = []
    dupes = 0

    for name, script in ALL_PROCESSES.items():
        dupes += kill_duplicates(name, script)
        pids = get_pids(script)
        alive = any(pid_alive(p) for p in pids)

        if alive:
            write_pid(name, pids[-1])
        else:
            try:
                new_pid = start(name, script)
                started.append(name)
                log.info(f"Started {name} (pid={new_pid})")
            except Exception as e:
                log.error(f"Failed to start {name}: {e}")

    summary = f"Running: {len(ALL_PROCESSES)-len(started)}/10"
    if started:
        summary += f" | Started: {len(started)}"
    if dupes:
        summary += f" | Killed {dupes} dupes"
    log.info(summary)

    if started:
        msg = f"🔄 **Daemon Manager** — restarted {len(started)} process(es):\n" + "\n".join(f"  • {n}" for n in started)
        send_discord(msg)

    log.info("=== Daemon Manager done ===")
    fcntl.flock(lock_fd, fcntl.LOCK_UN)


if __name__ == "__main__":
    main()
