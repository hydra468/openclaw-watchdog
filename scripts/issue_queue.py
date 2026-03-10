#!/usr/bin/env python3
"""
Shared issue queue — communication channel between scanners and fixers.
Scanners WRITE issues. Fixers READ and RESOLVE issues.
Thread-safe via file locking.
"""

import json
import os
import time
import uuid
import fcntl
from datetime import datetime

# Auto-detect watchdog dir
_dir = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(_dir) in ("scanners", "fixers"):
    _dir = os.path.dirname(_dir)
QUEUE_FILE = os.path.join(_dir, "issues.json")


def _load():
    if not os.path.exists(QUEUE_FILE):
        return {"issues": []}
    with open(QUEUE_FILE) as f:
        try:
            return json.load(f)
        except Exception:
            return {"issues": []}


def _save(data):
    with open(QUEUE_FILE, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        json.dump(data, f, indent=2)
        fcntl.flock(f, fcntl.LOCK_UN)


def raise_issue(issue_type, target, details=None, severity="medium", cooldown_sec=3600):
    """
    Scanner calls this when it detects a problem.
    Deduplicates: same type+target already open/fixing → skip.
    Cooldown: won't re-raise same type+target within cooldown_sec even if resolved.
    """
    data = _load()
    now = int(time.time())

    for iss in data["issues"]:
        if iss["type"] == issue_type and iss["target"] == target:
            if iss["status"] in ("open", "fixing"):
                return iss["id"]
            if now - iss["detected_at"] < cooldown_sec:
                return iss["id"]

    issue = {
        "id": str(uuid.uuid4())[:8],
        "type": issue_type,
        "target": target,
        "severity": severity,
        "status": "open",
        "fix_attempts": 0,
        "detected_at": now,
        "detected_human": datetime.now().strftime("%H:%M:%S"),
        "last_fix_attempt": None,
        "resolved_at": None,
        "details": details or {},
    }
    data["issues"].append(issue)
    _save(data)
    return issue["id"]


def get_open_issues(issue_type=None):
    data = _load()
    issues = [i for i in data["issues"] if i["status"] in ("open", "fixing")]
    if issue_type:
        issues = [i for i in issues if i["type"] == issue_type]
    return issues


def mark_fixing(issue_id):
    data = _load()
    for iss in data["issues"]:
        if iss["id"] == issue_id:
            iss["status"] = "fixing"
            iss["fix_attempts"] += 1
            iss["last_fix_attempt"] = int(time.time())
    _save(data)


def mark_resolved(issue_id, note=""):
    data = _load()
    for iss in data["issues"]:
        if iss["id"] == issue_id:
            iss["status"] = "fixed"
            iss["resolved_at"] = int(time.time())
            iss["resolved_human"] = datetime.now().strftime("%H:%M:%S")
            iss["resolve_note"] = note
    _save(data)


def mark_failed(issue_id, error=""):
    data = _load()
    for iss in data["issues"]:
        if iss["id"] == issue_id:
            iss["status"] = "failed"
            iss["error"] = error
    _save(data)


def prune_old(max_age_sec=3600 * 6):
    data = _load()
    cutoff = int(time.time()) - max_age_sec
    data["issues"] = [
        i for i in data["issues"]
        if i["status"] in ("open", "fixing") or i.get("resolved_at", 0) > cutoff
    ]
    _save(data)


def get_all_issues():
    return _load().get("issues", [])
