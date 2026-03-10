#!/usr/bin/env python3
"""
Scanner 3 — Infrastructure (Gateway + Browser)
Runs every 30s. Checks gateway and all configured browser profiles.
15s startup delay to let services initialize.
"""

import sys
import os
import time
import logging

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import check_gateway, check_browser, BROWSER_PROFILES, WATCHDOG_DIR as WD
from issue_queue import raise_issue

SCAN_INTERVAL = 30

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [S3-Infra] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "scan3.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("s3")


def scan():
    if not check_gateway():
        raise_issue(
            issue_type="gateway_down",
            target="openclaw_gateway",
            severity="critical",
        )
        log.error("Gateway is DOWN")
    else:
        log.debug("Gateway: OK ✅")

    for profile in BROWSER_PROFILES:
        if not check_browser(profile):
            raise_issue(
                issue_type="browser_down",
                target=f"browser_{profile}",
                details={"profile": profile},
                severity="high",
            )
            log.warning(f"Browser ({profile}) is DOWN")
        else:
            log.debug(f"Browser ({profile}): OK ✅")


def main():
    log.info("Scanner 3 (infra) started — 15s startup delay")
    time.sleep(15)
    while True:
        try:
            scan()
        except Exception as e:
            log.error(f"Scan error: {e}")
        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    main()
