#!/usr/bin/env python3
"""
Fixer 2 — OpenClaw Cron Full Authority Recovery
Full authority: resets crons, bumps timeouts, rewrites prompts.
Does whatever it takes. Nothing stays broken.
"""

import sys
import os
import json
import time
import logging

WATCHDOG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WATCHDOG_DIR)
from shared import (
    fix_openclaw_cron, restart_gateway, check_gateway,
    send_discord, WATCHDOG_DIR as WD, run, get_openclaw_crons, now_ts,
    FAST_PROMPTS, MAX_TIMEOUT_SECONDS,
)
from issue_queue import get_open_issues, mark_fixing, mark_resolved, mark_failed

FIX_INTERVAL = 20
TIMEOUT_BUMP_FACTOR = 1.5

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [F2-OcCrons] %(message)s",
    handlers=[logging.FileHandler(os.path.join(WD, "fix2.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("f2")

prompt_rewritten = set()


def get_job(job_id_or_name):
    for j in get_openclaw_crons():
        if j.get("id") == job_id_or_name or j.get("name") == job_id_or_name:
            return j
    return None


def simple_reset(job_id, job_name):
    fix_openclaw_cron(job_id, job_name)
    time.sleep(2)


def bump_timeout(job_id, current_sec):
    new_sec = min(int(current_sec * TIMEOUT_BUMP_FACTOR), MAX_TIMEOUT_SECONDS)
    if new_sec <= current_sec:
        return False, current_sec
    out, code = run(f"openclaw cron edit {job_id} --timeout-seconds {new_sec} 2>/dev/null")
    return code == 0, new_sec


def rewrite_prompt(job_id, new_prompt):
    escaped = new_prompt.replace("'", "'\\''")
    _, code = run(f"openclaw cron edit {job_id} --message '{escaped}' 2>/dev/null", timeout=30)
    return code == 0


def fix_cron_errors(issue):
    name = issue["target"]
    job_id = issue["details"].get("job_id", name)
    errs = issue["details"].get("consecutive_errors", 0)
    last_err = issue["details"].get("last_error", "")
    attempts = issue["fix_attempts"]

    mark_fixing(issue["id"])

    is_timeout = "timed out" in last_err.lower() or "timeout" in last_err.lower()

    job = get_job(job_id) or get_job(name)
    current_timeout = 600
    if job:
        current_timeout = job.get("payload", {}).get("timeoutSeconds", 600)
        job_id = job.get("id", job_id)

    if is_timeout and attempts == 0:
        bumped, new_t = bump_timeout(job_id, current_timeout)
        simple_reset(job_id, name)
        note = f"timeout bumped {current_timeout}s→{new_t}s + reset" if bumped else "reset (timeout already max)"
        mark_resolved(issue["id"], note)
        send_discord(f"🔧 **[F2] Timeout fix**\n**Job:** `{name}`\n**Action:** {note}")

    elif is_timeout and attempts == 1:
        if current_timeout < MAX_TIMEOUT_SECONDS:
            bumped, new_t = bump_timeout(job_id, current_timeout)
            simple_reset(job_id, name)
            mark_resolved(issue["id"], f"timeout bumped to {new_t}s")
            send_discord(f"🔧 **[F2] 2nd timeout fix**\n**Job:** `{name}`\n**Timeout:** {new_t}s")
        elif name in FAST_PROMPTS and name not in prompt_rewritten:
            ok = rewrite_prompt(job_id, FAST_PROMPTS[name])
            simple_reset(job_id, name)
            if ok:
                prompt_rewritten.add(name)
                mark_resolved(issue["id"], "prompt rewritten to fast version")
                send_discord(f"🔧 **[F2] Prompt rewritten**\n**Job:** `{name}`\n**Reason:** timeout at max")
            else:
                mark_resolved(issue["id"], "prompt rewrite failed — reset only")
        else:
            simple_reset(job_id, name)
            mark_resolved(issue["id"], "max timeout, no fast prompt — reset only")

    elif is_timeout and attempts >= 2 and name in FAST_PROMPTS and name not in prompt_rewritten:
        ok = rewrite_prompt(job_id, FAST_PROMPTS[name])
        simple_reset(job_id, name)
        if ok:
            prompt_rewritten.add(name)
            mark_resolved(issue["id"], f"prompt rewritten (attempt {attempts})")
            send_discord(f"🔧 **[F2] Prompt rewritten (attempt {attempts})**\n**Job:** `{name}`")
        else:
            mark_resolved(issue["id"], "prompt rewrite failed — reset")

    elif not is_timeout and attempts == 0:
        simple_reset(job_id, name)
        mark_resolved(issue["id"], f"reset (error: {last_err[:60]})")
        send_discord(f"🔧 **[F2] Cron reset**\n**Job:** `{name}`\n**Error:** `{last_err[:100]}`")

    elif attempts >= 3:
        simple_reset(job_id, name)
        mark_failed(issue["id"], f"{attempts} attempts")
        send_discord(
            f"🚨 **[F2] Still failing after {attempts} attempts**\n"
            f"**Job:** `{name}`\n**Error:** `{last_err[:150]}`\n"
            f"Reset applied. Manual inspection may be needed.",
            urgent=True,
        )
    else:
        simple_reset(job_id, name)
        mark_resolved(issue["id"], f"reset (attempt {attempts})")


def fix_cron_list_failed(issue):
    mark_fixing(issue["id"])
    if not check_gateway():
        if restart_gateway():
            mark_resolved(issue["id"], "gateway restarted")
            send_discord("🔧 **[F2] Gateway restarted** — cron list was failing")
        else:
            mark_failed(issue["id"], "gateway restart failed")
    else:
        mark_resolved(issue["id"], "transient — gateway fine")


def main():
    log.info("Fixer 2 (full authority) started")
    while True:
        try:
            for issue in get_open_issues("openclaw_cron_errors"):
                fix_cron_errors(issue)
            for issue in get_open_issues("openclaw_cron_list_failed"):
                fix_cron_list_failed(issue)
        except Exception as e:
            log.error(f"Fix error: {e}")
        time.sleep(FIX_INTERVAL)


if __name__ == "__main__":
    main()
