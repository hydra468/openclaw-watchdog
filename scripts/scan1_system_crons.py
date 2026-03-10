#!/usr/bin/env python3
"""
Scanner 1 — System Cron Health
Runs every 60s. Checks system crontab jobs by log staleness.
Verifies every expected crontab entry is present.
Raises issues to queue. Does NOT fix anything.
"""

import sys
import os
import time
import logging

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import SYSTEM_CRON_JOBS, WATCHDOG_CRON_ENTRIES, get_current_crontab, check_log_staleness, now_ts, WATCHDOG_DIR as WD
from issue_queue import raise_issue, prune_old

SCAN_INTERVAL = 60

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [S1-SysCrons] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "scan1.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("s1")


def scan():
    current_crontab = get_current_crontab()

    for label, log_path, max_stale, cron_line in SYSTEM_CRON_JOBS:
        ok, stale = check_log_staleness(label, log_path, max_stale)
        if not ok:
            mins = stale // 60 if stale > 0 else -1
            raise_issue(
                issue_type="system_cron_stale",
                target=label,
                details={"log_path": log_path, "stale_sec": stale, "max_stale": max_stale, "cron_line": cron_line},
                severity="high" if stale > max_stale * 3 else "medium",
            )
            log.warning(f"{label} stale ({mins}m)")

    all_expected = [line for _, _, _, line in SYSTEM_CRON_JOBS] + WATCHDOG_CRON_ENTRIES
    for entry in all_expected:
        key = entry.split(" >> ")[0].strip()
        if key not in current_crontab:
            raise_issue(
                issue_type="crontab_entry_missing",
                target=key[:80],
                details={"full_entry": entry},
                severity="high",
            )
            log.warning(f"Crontab entry missing: {key[:60]}...")


def main():
    log.info("Scanner 1 (system crons) started")
    while True:
        try:
            prune_old()
            scan()
        except Exception as e:
            log.error(f"Scan error: {e}")
        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    main()
