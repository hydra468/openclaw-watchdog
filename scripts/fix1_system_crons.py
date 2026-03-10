#!/usr/bin/env python3
"""
Fixer 1 — System Cron Repair
Handles: system_cron_stale, crontab_entry_missing
Actions: restore missing crontab entries, run stuck jobs manually.
"""

import sys
import os
import time
import logging

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import restore_crontab_entry, run, send_discord, WATCHDOG_DIR as WD
from issue_queue import get_open_issues, mark_fixing, mark_resolved, mark_failed

FIX_INTERVAL = 15

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [F1-SysCrons] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "fix1.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("f1")


def fix_crontab_missing(issue):
    entry = issue["details"].get("full_entry", "")
    if not entry:
        mark_failed(issue["id"], "no full_entry in details")
        return
    mark_fixing(issue["id"])
    restored = restore_crontab_entry(entry)
    if restored:
        mark_resolved(issue["id"], f"restored: {entry[:60]}...")
        send_discord(f"🔧 **[F1] Crontab entry restored**\n`{entry[:80]}`")
    else:
        mark_resolved(issue["id"], "already present")


def fix_stale_cron(issue):
    label = issue["target"]
    cron_line = issue["details"].get("cron_line", "")
    stale_sec = issue["details"].get("stale_sec", 0)
    max_stale = issue["details"].get("max_stale", 900)

    mark_fixing(issue["id"])

    if cron_line:
        restore_crontab_entry(cron_line)

    # If very stale, run the job manually
    if stale_sec > max_stale * 1.5 and cron_line:
        parts = cron_line.strip().split(None, 5)
        if len(parts) >= 6:
            cmd = parts[5].split(">>")[0].strip()
            out, code = run(cmd, timeout=120)
            if code == 0:
                mark_resolved(issue["id"], f"ran manually, exit 0")
                send_discord(f"🔧 **[F1] Stuck cron ran manually**\n**Job:** {label}\n**Stale:** {stale_sec//60}min")
                return

    mark_resolved(issue["id"], "crontab restored, will run on next tick")
    send_discord(f"🔧 **[F1] Stale cron fixed**\n**Job:** {label}\n**Was stale:** {stale_sec//60}min")


def main():
    log.info("Fixer 1 (system crons) started")
    while True:
        try:
            for issue in get_open_issues("crontab_entry_missing"):
                fix_crontab_missing(issue)
            for issue in get_open_issues("system_cron_stale"):
                if issue["fix_attempts"] < 5:
                    fix_stale_cron(issue)
                else:
                    mark_failed(issue["id"], f"exceeded max attempts ({issue['fix_attempts']})")
                    send_discord(f"❌ **[F1] Gave up**\n**Job:** {issue['target']}", urgent=True)
        except Exception as e:
            log.error(f"Fix error: {e}")
        time.sleep(FIX_INTERVAL)


if __name__ == "__main__":
    main()
