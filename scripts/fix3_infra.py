#!/usr/bin/env python3
"""
Fixer 3 — Infrastructure Repair (Gateway + Browser)
Handles: gateway_down, browser_down
Fast loop (10s) — infra being down kills everything.
"""

import sys
import os
import time
import logging

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import check_gateway, restart_gateway, check_browser, restart_browser, send_discord, WATCHDOG_DIR as WD
from issue_queue import get_open_issues, mark_fixing, mark_resolved, mark_failed

FIX_INTERVAL = 10

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [F3-Infra] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "fix3.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("f3")


def fix_gateway(issue):
    mark_fixing(issue["id"])
    if restart_gateway():
        mark_resolved(issue["id"], "gateway restarted")
        send_discord("🔧 **[F3] Gateway restarted** — was down, now running ✅")
    elif issue["fix_attempts"] >= 3:
        mark_failed(issue["id"], "3 restart attempts failed")
        send_discord("❌ **[F3] Gateway restart FAILED** — needs manual intervention", urgent=True)


def fix_browser(issue):
    profile = issue["details"].get("profile", "openclaw")
    mark_fixing(issue["id"])
    if restart_browser(profile):
        mark_resolved(issue["id"], f"browser ({profile}) restarted")
        send_discord(f"🔧 **[F3] Browser restarted** — profile: {profile} ✅")
    elif issue["fix_attempts"] >= 3:
        mark_failed(issue["id"], f"3 attempts failed for {profile}")
        send_discord(f"❌ **[F3] Browser restart FAILED** — profile: {profile}", urgent=True)


def main():
    log.info("Fixer 3 (infra) started")
    while True:
        try:
            for issue in get_open_issues("gateway_down"):
                fix_gateway(issue)
            for issue in get_open_issues("browser_down"):
                fix_browser(issue)
        except Exception as e:
            log.error(f"Fix error: {e}")
        time.sleep(FIX_INTERVAL)


if __name__ == "__main__":
    main()
