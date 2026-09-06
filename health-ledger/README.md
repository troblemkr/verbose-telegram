# health-ledger

Your Garmin watch and Renpho scale data, in a database you own, that Claude can read.

```
Garmin Connect ──┐                                   ┌── Claude Desktop
                 ├─► hl sync ─► health.db (SQLite) ─► MCP server ─┤
Renpho Health ───┘   (daily)     on your computer     (read-only)  └── Claude Code
```

Claude never talks to Garmin or Renpho. It reads your local copy. If a vendor
breaks its (unofficial) API, you get stale data, not a broken assistant.

## What you need

- A Mac or Linux computer that you use regularly (the sync runs there).
- Python 3.12 or newer. On a Mac: `brew install python@3.12`, or download from python.org.
- Claude Desktop and/or Claude Code.

## Try it in five minutes with sample data (no accounts needed)

```bash
cd health-ledger
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .

hl demo          # loads 90 days of realistic sample data
hl mcp-config    # prints the config to paste into Claude Desktop, and one command for Claude Code
```

Paste the config where `hl mcp-config` tells you, restart Claude Desktop (or run `/mcp` in Claude Code), then ask:

> Give me my weekly health review.

Claude will call the `health_overview`, `body_composition` and `activities` tools and write you a review.
Try `Should I train hard today?` and `Is my weight actually going down or is it noise?` too.

## Connect your real accounts

```bash
hl login garmin    # one-time. Asks for email + password + the 2FA code Garmin sends. Saves refreshable tokens; your password is not stored.
hl login renpho    # Renpho has no tokens, so your email + password are stored locally in ~/.health-ledger/secrets.json (owner-only file).
hl demo --clear    # (optional) remove the sample data before syncing real data
hl sync            # first run pulls the last 30 days; later runs pull what is new
hl status          # what is in the ledger and when it was last synced
```

Things to know:

- Use the account from the **Renpho Health** app (blue icon). The old "Renpho" app uses a dead API.
- Garmin sometimes answers `429 Too Many Requests`. That is a temporary, account-level block of roughly an hour. Wait; do not retry in a loop. `hl sync` stops itself the moment it sees one.
- Sync once a day, ideally after your phone has synced your watch. More often gains nothing and risks the block above.
- A first backfill of many months is slow on purpose (one Garmin call per endpoint per day with pauses). Use `hl sync garmin --days 90`, then leave it alone.
- Raw vendor responses are kept in `~/.health-ledger/raw/` so field mappings can be fixed later without re-fetching. Delete the folder any time.

### Run the sync automatically every morning (macOS)

```bash
crontab -e
# add one line (adjust the path); 07:30 every day:
30 7 * * * /path/to/health-ledger/.venv/bin/hl sync >> ~/.health-ledger/sync.log 2>&1
```

## Tell Claude about yourself

`hl init` creates `~/.health-ledger/profile.md`. Put your goals, injuries and how you like to be coached in it.
Claude reads it every time through the `health://profile` resource. Add context to specific days with
`hl note 2026-09-05 illness "head cold"` so Claude can explain the dips.

## What Claude can do (the MCP tools)

| Tool | What it answers |
|---|---|
| `health_overview(days)` | "How am I doing?" Recent window vs your own 28-day baseline for sleep, HRV, RHR, stress, Body Battery, readiness, steps, load, weight trend |
| `daily_metrics(start, end, metrics, granularity)` | A table of chosen metrics per day or per week |
| `sleep_detail(date)` | One night in full, with context |
| `activities(...)`, `activity_detail(id)` | Workouts with load and Training Effect |
| `body_composition(start, end)` | Weigh-ins plus trend weight (smoothed), slope per week, and caveats about impedance scales |
| `trends(metric, window_days)` | One metric over time: mean, sd, latest z-score, rolling mean, slope, anomalies |
| `correlate(a, b, lag_days)` | Does A relate to B N days later? Pearson and Spearman with n and caveats |
| `query_sql(sql)` | Anything else, read-only, 200 rows, 5 s |
| `sync_status()` | Freshness and last errors |

Resources: `health://schema`, `health://glossary`, `health://profile`.
Prompts: `weekly_review`, `readiness_check`, `weight_trend_review`.

Every answer carries units, the date range covered, row counts and data freshness, so Claude can tell you when
something is stale or thin instead of guessing.

## Where things live

```
~/.health-ledger/
  health.db        the ledger (SQLite). Back this file up.
  profile.md       your goals and context (you edit it)
  garmin_tokens/   Garmin session tokens. Treat like a password.
  secrets.json     Renpho email + password, owner-only permissions
  raw/             raw vendor payloads, safe to delete
```

Override the folder with `HEALTH_LEDGER_HOME=/some/where`.

## Security posture

- The MCP server opens the database read-only and holds no credentials. Even a misbehaving prompt cannot log in to a vendor or change your data.
- Only `hl sync` writes, and only it knows your credentials. Run it on your own machine.
- Never put your Garmin or Renpho password into a cloud environment, a shared machine, or git. The `.gitignore` already excludes every personal file.
- Both vendor integrations are unofficial (they imitate the vendor's own mobile app). This is your own data via your own login, but the vendors do not promise it will keep working. The design isolates that risk to the sync step.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests use synthetic data and fake vendor clients; no network, no credentials. `tests/test_garmin.py` documents the
Garmin payload shapes the adapter expects. If a real sync shows a field arriving `NULL`, compare `~/.health-ledger/raw/garmin/<date>/*.json`
against those fixtures and adjust the normaliser.

Layout:

```
src/health_ledger/
  cli.py          hl command
  db.py           schema, upserts, sync bookkeeping
  ledger.py       every question Claude can ask, as plain functions
  metrics.py      rolling means, EWMA trend weight, z-scores, correlations
  mcp_server.py   the MCP server (thin: it just calls ledger.py)
  sources/        garmin.py, renpho.py, demo.py (one adapter per source)
```

## Roadmap

1. Use it for a week with real data. Fix the field mappings that real payloads prove wrong.
2. Scheduled sync on a machine that is always on (Raspberry Pi or small VPS).
3. Remote access from claude.ai web and mobile: the same server over Streamable HTTP behind OAuth.
4. Fallback source adapters (Intervals.icu, Garmin GDPR export) behind the same interface.
