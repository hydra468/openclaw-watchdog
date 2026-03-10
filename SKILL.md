---
name: openclaw-watchdog
description: Self-healing watchdog system for OpenClaw deployments. Monitors gateway, browser, system crontab, and OpenClaw cron jobs — auto-fixes problems with zero AI credits. Use when setting up system monitoring, self-healing automation, or when the user wants their OpenClaw to auto-recover from failures. Includes 5 scanners, 5 fixers, a daemon manager, and Discord alerting.
---

# OpenClaw Watchdog

Self-healing monitor that keeps your entire OpenClaw stack alive. Zero AI credits — pure Python.

## What It Does

- Detects gateway/browser crashes → auto-restarts them
- Detects OpenClaw cron failures → resets, bumps timeouts, rewrites prompts
- Detects missing crontab entries → restores them
- Detects dead watchdog processes → restarts them
- Nuclear mode: if 3+ critical issues pile up → full system reset
- Discord alerts: posts fixes and escalates what it can't handle
- Silent when everything is healthy — zero spam

## Architecture

11 Python processes: 5 scanners (detect only) + 5 fixers (auto-fix) + 1 daemon manager (keeps all alive).

For full architecture details, see [references/architecture.md](references/architecture.md).

## Setup

### Prerequisites

- OpenClaw installed and running
- Python 3.8+
- A Discord webhook URL (for alerts)
- Your Discord user ID (for urgent pings)

### Quick Start

```bash
python3 scripts/setup.py \
  --workspace /path/to/your/openclaw/workspace \
  --webhook "https://discord.com/api/webhooks/YOUR/WEBHOOK" \
  --user-id "YOUR_DISCORD_USER_ID" \
  --auto-detect
```

The setup script will:
1. Create `watchdog/` directory in your workspace
2. Auto-detect your system crons and OpenClaw crons
3. Copy all scanner/fixer scripts
4. Install the daemon manager crontab entry (runs every 2 min)
5. Start all 10 processes

### Manual Setup (if --auto-detect misses something)

Edit `watchdog/config.json` after setup:

```json
{
  "discord_webhook": "https://discord.com/api/webhooks/...",
  "discord_user_id": "123456789",
  "workspace": "/path/to/workspace",
  "browser_profiles": ["openclaw"],
  "system_cron_jobs": [
    {
      "label": "My Scanner",
      "log_path": "/path/to/scanner.log",
      "max_stale_seconds": 900,
      "crontab_line": "*/5 * * * * python3 /path/to/scanner.py >> /path/to/scanner.log 2>&1"
    }
  ],
  "openclaw_cron_names": ["my-cron-1", "my-cron-2"],
  "fast_prompts": {
    "my-cron-1": "Lean fast version of the prompt for when it keeps timing out"
  },
  "max_consecutive_errors": 3,
  "max_timeout_seconds": 1800,
  "nuclear_threshold": 3,
  "nuclear_cooldown_seconds": 1800
}
```

Then restart the daemon manager:
```bash
python3 watchdog/daemon_manager.py
```

## Configuration Reference

| Key | Type | Description |
|-----|------|-------------|
| `discord_webhook` | string | Discord webhook URL for posting alerts |
| `discord_user_id` | string | Your Discord ID — gets pinged on urgent issues |
| `workspace` | string | Path to your OpenClaw workspace root |
| `browser_profiles` | string[] | Browser profiles to monitor (e.g. `["openclaw"]`) |
| `system_cron_jobs` | object[] | System crontab jobs to watch (label, log_path, max_stale_seconds, crontab_line) |
| `openclaw_cron_names` | string[] | Names of OpenClaw cron jobs to monitor |
| `fast_prompts` | object | Lean replacement prompts for cron jobs that keep timing out (key = cron name) |
| `max_consecutive_errors` | number | Error threshold before raising issue (default: 3) |
| `max_timeout_seconds` | number | Max timeout fix2 will bump to (default: 1800) |
| `nuclear_threshold` | number | Critical issues needed to trigger nuclear reset (default: 3) |
| `nuclear_cooldown_seconds` | number | Minimum time between nuclear resets (default: 1800) |

## Verifying It Works

```bash
# Check all processes are running
ps aux | grep -E "scan[1-5]|fix[1-5]" | grep watchdog | grep -v grep | wc -l
# Should show 10

# Check daemon manager log
tail -20 watchdog/daemon_manager.log

# Check issue queue
cat watchdog/issues.json | python3 -m json.tool
```

## Stopping the Watchdog

```bash
# Kill all processes
pkill -f "watchdog/scanners"
pkill -f "watchdog/fixers"

# Remove daemon manager from crontab
crontab -l | grep -v daemon_manager | crontab -
```

## Troubleshooting

**Processes keep dying**: Check the individual log files (`watchdog/scan1.log`, `watchdog/fix1.log`, etc.). Common cause: Python path issues.

**Discord spam**: Increase cooldown in `issue_queue.py` `raise_issue()` `cooldown_sec` parameter, or increase `SCAN_INTERVAL` in individual scanners.

**False "gateway down" alerts on restart**: scan3 has a 15s startup delay for this reason. If your gateway takes longer to start, increase the `time.sleep(15)` in `scan3_infra.py`.

**Nuclear mode keeps firing**: Raise `nuclear_threshold` in config or increase `nuclear_cooldown_seconds`.

## Lessons Learned (from production)

These bugs were hit and fixed during real deployment. The scripts already handle them, but know the patterns:

1. **PATH injection**: System crontab doesn't inherit your shell PATH. All subprocess calls inject `/opt/homebrew/bin:/usr/local/bin` to find `openclaw`.
2. **Stale error filtering**: A cron that failed 8 hours ago isn't actionable now — scan2 skips errors older than 1 hour.
3. **Duplicate process prevention**: daemon_manager uses a lock file + kills duplicates. fix5 only reacts to issue queue items, never proactively starts processes.
4. **Startup delay**: scan3 waits 15s before first check to avoid false alerts during normal gateway restarts.
5. **Issue cooldown**: Same type+target won't re-raise within 1 hour even after resolution, preventing rapid re-raise loops.
