#!/usr/bin/env python3
"""
Scanner 2 — OpenClaw Cron Error States
Runs every 90s. Checks all OpenClaw crons for consecutive errors.

Key rules:
- Only raises if last run was recent (stale errors from hours ago are not actionable)
- Per-job cooldown: won't re-raise same job within 2 hours
"""

import sys
import os
import time
import logging

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import get_openclaw_crons, OPENCLAW_CRON_NAMES, now_ts, WATCHDOG_DIR as WD
from issue_queue import raise_issue

SCAN_INTERVAL = 90
RAISE_COOLDOWN = 7200   # 2h between raises for same job
STALE_RUN_SKIP = 3600   # 1h — if last run >1h ago, wait for next scheduled run

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [S2-OcCrons] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "scan2.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("s2")

last_raised = {}


def scan():
    now = now_ts()
    jobs = get_openclaw_crons()
    if not jobs:
        raise_issue("openclaw_cron_list_failed", "openclaw_gateway",
                     {"reason": "cron list returned empty"}, severity="critical")
        return

    for job in jobs:
        name = job.get("name", "unknown")
        if not job.get("enabled", True):
            continue

        state = job.get("state", {})
        errs = state.get("consecutiveErrors", 0)
        last_err = state.get("lastError", "")
        job_id = job.get("id", name)
        last_run = (state.get("lastRunAtMs") or 0) // 1000
        next_run = (state.get("nextRunAtMs") or 0) // 1000

        if errs < 2:
            continue

        run_age = now - last_run if last_run else 99999
        if run_age > STALE_RUN_SKIP and next_run > now:
            log.info(f"{name}: {errs} errors but stale ({run_age//60}m ago), skipping")
            continue

        if now - last_raised.get(name, 0) < RAISE_COOLDOWN:
            continue

        severity = "critical" if errs >= 5 else ("high" if errs >= 3 else "medium")
        raise_issue(
            issue_type="openclaw_cron_errors",
            target=name,
            details={"job_id": job_id, "consecutive_errors": errs,
                     "last_error": last_err, "run_age_sec": run_age},
            severity=severity,
        )
        last_raised[name] = now
        log.warning(f"{name}: {errs} errors (run_age={run_age//60}m)")


def main():
    log.info("Scanner 2 (OpenClaw crons) started")
    while True:
        try:
            scan()
        except Exception as e:
            log.error(f"Scan error: {e}")
        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    main()
