# 🐺 OpenClaw Watchdog

**Self-healing monitoring system for [OpenClaw](https://github.com/openclaw/openclaw) deployments.**

Zero AI credits. Pure Python. Your OpenClaw stays alive while you sleep.

---

## What It Does

| Problem | Watchdog Response |
|---------|-------------------|
| Gateway crashes | Auto-restarts it |
| Browser goes down | Auto-restarts it |
| Cron job fails repeatedly | Resets it, bumps timeout, rewrites prompt if needed |
| Crontab entry disappears | Restores it |
| Watchdog process dies | Restarts itself |
| 3+ critical issues pile up | Full system nuclear reset |
| Everything is healthy | Stays completely silent |

All alerts go to a Discord channel via webhook. You get pinged only when something can't be auto-fixed.

## Architecture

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
           │ issues.json   │  ← shared queue
           └──────┬───────┘
                  │
                  ▼
           Discord alerts
```

**Scanners** detect problems. **Fixers** resolve them. They communicate through a thread-safe JSON issue queue. Clean separation — no loops, no conflicts.

### The 10 Processes

| # | Process | What it does | Loop |
|---|---------|-------------|------|
| S1 | System Cron Scanner | Checks crontab jobs by log staleness | 60s |
| S2 | OpenClaw Cron Scanner | Detects consecutive cron errors | 90s |
| S3 | Infra Scanner | Gateway + browser health checks | 30s |
| S4 | Process Health Scanner | Monitors all scanner/fixer processes | 45s |
| S5 | Issue Reporter | Posts alerts to Discord (silent when clean) | 30s |
| F1 | System Cron Fixer | Restores crontab entries, runs stuck jobs | 15s |
| F2 | OpenClaw Cron Fixer | **Full authority**: reset, bump timeout, rewrite prompts | 20s |
| F3 | Infra Fixer | Restarts gateway/browser | 10s |
| F4 | Nuclear Escalation | Full system reset when everything's on fire | 30s |
| F5 | Self Healer | Restarts dead watchdog processes | 20s |

## Quick Start

### Prerequisites

- [OpenClaw](https://github.com/openclaw/openclaw) installed and running
- Python 3.8+
- A Discord webhook URL ([how to create one](https://support.discord.com/hc/en-us/articles/228383668))
- Your Discord user ID ([how to find it](https://support.discord.com/hc/en-us/articles/206346498))

### Install & Setup

```bash
# Clone the repo
git clone https://github.com/hydra468/openclaw-watchdog.git
cd openclaw-watchdog

# Run setup (auto-detects your existing crons)
python3 scripts/setup.py \
  --workspace /path/to/your/openclaw/workspace \
  --webhook "https://discord.com/api/webhooks/YOUR/WEBHOOK" \
  --user-id "YOUR_DISCORD_USER_ID" \
  --auto-detect
```

That's it. The setup script will:
1. Create the `watchdog/` directory in your workspace
2. Auto-detect your system crons and OpenClaw crons
3. Copy all scripts into place
4. Install the daemon manager crontab (runs every 2 min)
5. Start all 10 processes

### Or Install as an OpenClaw Skill

Download the `.skill` file from [Releases](https://github.com/hydra468/openclaw-watchdog/releases) and install it:

```bash
openclaw skill install openclaw-watchdog.skill
```

## Configuration

After setup, edit `watchdog/config.json` to customize:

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
    "my-cron-1": "Lean fast version of the prompt when it keeps timing out"
  }
}
```

| Setting | Default | Description |
|---------|---------|-------------|
| `browser_profiles` | `["openclaw"]` | Browser profiles to monitor |
| `max_consecutive_errors` | `3` | Errors before raising an issue |
| `max_timeout_seconds` | `1800` | Max timeout F2 will bump to |
| `nuclear_threshold` | `3` | Critical issues needed for nuclear reset |
| `nuclear_cooldown_seconds` | `1800` | Min time between nuclear resets |

## How It Heals

### Timeout Escalation (F2)

When a cron job keeps timing out, F2 escalates progressively:

1. **First timeout** → Bump timeout by 1.5x, reset cron
2. **Second timeout** → Bump again, or rewrite prompt to fast version
3. **Third timeout** → Force prompt rewrite if available
4. **Still failing** → Mark failed, ping you

### Nuclear Mode (F4)

When 3+ critical issues pile up or 2+ issues are stuck for 5+ minutes:

1. Reinstall full crontab from config
2. Restart gateway
3. Restart all browser profiles
4. Reset all errored OpenClaw crons
5. 30-minute cooldown before it can fire again

## Verifying It Works

```bash
# Check all processes are running (should show 10)
ps aux | grep -E "scan[1-5]|fix[1-5]" | grep watchdog | grep -v grep | wc -l

# Check daemon manager log
tail -20 watchdog/daemon_manager.log

# View the issue queue
cat watchdog/issues.json | python3 -m json.tool
```

## Stopping

```bash
# Kill all watchdog processes
pkill -f "watchdog/scanners"
pkill -f "watchdog/fixers"

# Remove daemon manager from crontab
crontab -l | grep -v daemon_manager | crontab -
```

## Lessons from Production

These were real bugs hit in production. The code already handles them:

1. **PATH injection** — crontab doesn't inherit your shell PATH. All subprocess calls inject `/opt/homebrew/bin:/usr/local/bin`.
2. **Stale error filtering** — A cron that failed 8 hours ago isn't actionable. scan2 ignores errors older than 1 hour.
3. **Duplicate prevention** — daemon_manager uses a lock file. fix5 only reacts to queue items, never starts processes proactively.
4. **Startup delay** — scan3 waits 15s before first check to avoid false alerts during gateway restarts.
5. **Issue cooldown** — Same issue won't re-raise within 1 hour, even after resolution.

## License

MIT — do whatever you want with it.

---

Built with 🐺 by [@hydra468](https://github.com/hydra468) and [Ryuga](https://github.com/openclaw/openclaw)
