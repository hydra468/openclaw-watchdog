# Watchdog Architecture

## Overview

The watchdog is a self-healing monitor for OpenClaw deployments. It runs 11 persistent Python processes that detect and auto-fix problems with zero AI credits.

```
┌─────────────────────────────────────────────┐
│           daemon_manager (cron */2)          │
│    Keeps all 10 processes alive, kills dupes │
└────────────────────┬────────────────────────┘
                     │
         ┌───────────┴───────────┐
         │                       │
    5 SCANNERS               5 FIXERS
    (detect only)            (auto-fix)
         │                       │
         └───────┐   ┌──────────┘
                 ▼   ▼
           ┌──────────────┐
           │ issues.json   │  ← shared issue queue
           └──────┬───────┘
                  │
                  ▼
           Discord alerts
```

## Scanners (detect only — never fix)

| Scanner | What it watches | Loop interval |
|---------|----------------|---------------|
| scan1 | System crontab: log staleness + missing entries | 60s |
| scan2 | OpenClaw crons: consecutive error states | 90s |
| scan3 | Gateway + browser health | 30s (15s startup delay) |
| scan4 | All 10 scanner/fixer process health | 45s |
| scan5 | Issue queue → Discord reporter | 30s |

## Fixers (auto-fix — read from issue queue)

| Fixer | What it fixes | Loop interval | Authority |
|-------|--------------|---------------|-----------|
| fix1 | Missing crontab entries, stale system crons | 15s | Restore entries, run stuck jobs |
| fix2 | OpenClaw cron errors | 20s | **Full authority**: reset, bump timeout, rewrite prompts |
| fix3 | Gateway/browser down | 10s | Restart services |
| fix4 | Mass failures (nuclear mode) | 30s | Full system reset |
| fix5 | Dead scanner/fixer processes | 20s | Restart processes |

## Issue Queue (issues.json)

Thread-safe JSON file with file locking. Issue lifecycle:

```
open → fixing → fixed (or failed)
```

- **Deduplication**: Same type+target can't be raised twice while open
- **Cooldown**: Same type+target won't re-raise within 1 hour even after resolution
- **Pruning**: Resolved/failed issues auto-pruned after 6 hours

## Fix Escalation Strategy (fix2)

1. **Attempt 0 (timeout)**: Bump timeout by 1.5x, reset cron
2. **Attempt 1 (timeout)**: Bump again or rewrite prompt to fast version
3. **Attempt 2+ (timeout)**: Force prompt rewrite if available
4. **Attempt 0 (other error)**: Simple reset
5. **Attempt 3+**: Mark failed, urgent ping to owner

## Nuclear Mode (fix4)

Triggers when 3+ critical issues OR 2+ failed issues are stuck for 5+ minutes:

1. Reinstall full crontab from config
2. Restart gateway
3. Restart all browser profiles
4. Reset all errored OpenClaw crons
5. Mark all triggered issues as resolved (they'll re-raise if still broken)
6. 30-minute cooldown between nuclear runs

## Discord Alerts

- **New issue detected**: Posted with severity icon, fixer is already on it
- **Issue resolved**: Confirmation with fix details
- **Issue failed**: Urgent ping — needs manual intervention
- **Hourly summary**: Only if open/failed issues exist. Silent otherwise.

## Key Design Decisions

1. **Scanners never fix. Fixers never scan.** Clean separation prevents loops.
2. **daemon_manager owns process lifecycle.** fix5 only handles issue queue items reactively.
3. **PATH injection**: All subprocess calls inject `/opt/homebrew/bin:/usr/local/bin` to ensure `openclaw` CLI is always findable.
4. **Startup delay on scan3**: 15s delay prevents false "gateway down" alerts during normal restarts.
5. **Stale error filtering on scan2**: Errors from runs that happened hours ago aren't actionable — wait for next scheduled run.
6. **Lock file on daemon_manager**: Prevents multiple instances from crontab overlap.
