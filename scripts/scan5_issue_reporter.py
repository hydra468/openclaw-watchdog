#!/usr/bin/env python3
"""
Scanner 5 — Issue Reporter
Posts to Discord ONLY when something needs attention:
  - New issue detected (fixer is on it)
  - Issue resolved (confirmation)
  - Issue failed to fix (urgent ping)
  - Hourly summary ONLY if open/failed issues exist

Silent when everything is clean. Zero spam.
"""

import sys
import os
import time
import logging
from datetime import datetime

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import send_discord, WATCHDOG_DIR as WD, now_ts
from issue_queue import get_all_issues

SCAN_INTERVAL = 30
HOURLY_ALERT_INTERVAL = 3600

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [S5-Reporter] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "scan5.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("s5")

seen_open = set()
seen_resolved = set()
seen_failed = set()
last_hourly = 0


def check_and_report():
    global last_hourly
    all_issues = get_all_issues()
    now = now_ts()

    new_open_alerts = []
    new_resolved = []
    new_failed = []

    for iss in all_issues:
        iid = iss["id"]
        stat = iss["status"]
        sev = iss["severity"]
        sev_icon = {"critical": "🚨", "high": "⚠️", "medium": "🟡"}.get(sev, "⚠️")

        if stat in ("open", "fixing") and iid not in seen_open:
            seen_open.add(iid)
            new_open_alerts.append(
                f"{sev_icon} **{iss['type']}** → `{iss['target']}`"
                + (f"\n> Error: `{iss['details'].get('last_error','')[:100]}`"
                   if iss['details'].get('last_error') else "")
            )

        elif stat == "fixed" and iid not in seen_resolved and iid in seen_open:
            seen_resolved.add(iid)
            note = iss.get("resolve_note", "")
            new_resolved.append(f"✅ **{iss['type']}** → `{iss['target']}` fixed\n> {note[:100]}")

        elif stat == "failed" and iid not in seen_failed:
            seen_failed.add(iid)
            err = iss.get("error", iss["details"].get("last_error", "unknown"))
            new_failed.append(f"❌ **{iss['type']}** → `{iss['target']}`\n> Can't auto-fix: `{err[:120]}`")

    if new_open_alerts:
        urgent = any(i["severity"] == "critical" for i in all_issues
                     if i["status"] in ("open", "fixing") and i["id"] in seen_open)
        send_discord(f"**🔍 Detected — auto-fixing:**\n" + "\n".join(new_open_alerts), urgent=urgent)

    if new_resolved:
        send_discord(f"**✅ Auto-fixed:**\n" + "\n".join(new_resolved))

    if new_failed:
        send_discord(f"**🚨 Can't auto-fix — needs your attention:**\n" + "\n".join(new_failed), urgent=True)

    # Hourly summary only if issues exist
    open_now = [i for i in all_issues if i["status"] in ("open", "fixing")]
    failed_now = [i for i in all_issues if i["status"] == "failed"]

    if now - last_hourly >= HOURLY_ALERT_INTERVAL:
        last_hourly = now
        if open_now or failed_now:
            ts = datetime.now().strftime("%H:%M")
            lines = [f"**⏰ Hourly — still open issues ({ts}):**"]
            for iss in open_now[:5]:
                age = (now - iss["detected_at"]) // 60
                lines.append(f"  ⚠️ `{iss['type']}` → {iss['target']} ({age}m, attempts={iss['fix_attempts']})")
            for iss in failed_now[:3]:
                lines.append(f"  ❌ `{iss['type']}` → {iss['target']} (gave up)")
            send_discord("\n".join(lines), urgent=bool(failed_now))


def main():
    log.info("Scanner 5 (reporter) started — silent when clean")
    while True:
        try:
            check_and_report()
        except Exception as e:
            log.error(f"Reporter error: {e}")
        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    main()
