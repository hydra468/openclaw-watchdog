#!/usr/bin/env python3
"""
Fixer 4 — Escalation / Nuclear Mode
If 3+ critical issues are stuck OR 2+ failed issues linger:
  → Full system reset: crontab, gateway, browser, all OpenClaw crons.
Last resort. 30 min cooldown between nuclear runs.
"""

import sys
import os
import time
import logging
from datetime import datetime

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import (
    reinstall_full_crontab, restart_gateway, restart_browser,
    fix_openclaw_cron, get_openclaw_crons, send_discord,
    WATCHDOG_DIR as WD, BROWSER_PROFILES, now_ts,
    NUCLEAR_THRESHOLD, NUCLEAR_COOLDOWN,
)
from issue_queue import get_all_issues, mark_resolved

FIX_INTERVAL = 30
FAILED_MAX_AGE = 300  # 5 min

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [F4-Escalate] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "fix4.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("f4")

last_nuclear = 0


def check_for_nuclear():
    global last_nuclear
    now = now_ts()
    if now - last_nuclear < NUCLEAR_COOLDOWN:
        return

    all_issues = get_all_issues()
    critical_open = [i for i in all_issues if i["status"] in ("open", "fixing") and i["severity"] == "critical"]
    failed_stuck = [i for i in all_issues if i["status"] == "failed" and
                    now - (i.get("resolved_at") or now) > FAILED_MAX_AGE]

    if len(critical_open) < NUCLEAR_THRESHOLD and len(failed_stuck) < 2:
        return

    last_nuclear = now
    log.error(f"NUCLEAR MODE — {len(critical_open)} critical, {len(failed_stuck)} stuck")

    steps = []
    ts = datetime.now().strftime("%H:%M")

    try:
        reinstall_full_crontab()
        steps.append("✅ Full crontab reinstalled")
    except Exception as e:
        steps.append(f"❌ Crontab: {e}")

    try:
        ok = restart_gateway()
        steps.append(f"{'✅' if ok else '❌'} Gateway restart")
    except Exception as e:
        steps.append(f"❌ Gateway: {e}")

    for profile in BROWSER_PROFILES:
        try:
            ok = restart_browser(profile)
            steps.append(f"{'✅' if ok else '❌'} Browser ({profile}) restart")
        except Exception as e:
            steps.append(f"❌ Browser ({profile}): {e}")

    try:
        jobs = get_openclaw_crons()
        reset = 0
        for job in jobs:
            if job.get("state", {}).get("consecutiveErrors", 0) > 0:
                fix_openclaw_cron(job.get("id", job.get("name")), job.get("name"))
                reset += 1
        steps.append(f"✅ Reset {reset} OpenClaw crons")
    except Exception as e:
        steps.append(f"❌ Cron reset: {e}")

    for iss in critical_open + failed_stuck:
        mark_resolved(iss["id"], "nuclear reset applied")

    msg = (
        f"☢️ **[F4] NUCLEAR RESET — {ts}**\n"
        f"**Trigger:** {len(critical_open)} critical + {len(failed_stuck)} stuck\n"
        f"**Steps:**\n" + "\n".join(f"  {s}" for s in steps)
    )
    send_discord(msg, urgent=True)


def main():
    log.info("Fixer 4 (escalation) started")
    while True:
        try:
            check_for_nuclear()
        except Exception as e:
            log.error(f"Escalation error: {e}")
        time.sleep(FIX_INTERVAL)


if __name__ == "__main__":
    main()
