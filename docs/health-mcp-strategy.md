# Garmin + Renpho → Claude: Pre-Code Strategy

Status: strategy, no code yet. Written 2026-09-05.
Audience: one technical owner building a personal health assistant on Claude.

Research basis: two live, source-cited research passes (Garmin data access, Renpho data access) plus direct reads of the Claude Code on the web and cloud-environment docs. Four further research passes (aggregators, MCP ecosystem survey, Claude connector requirements, domain modelling) were cut short by an account spend limit. Claims that depend on those are marked **unverified**.

---

## 1. TL;DR

- **Nobody ships an official connector.** Garmin and Renpho have no MCP server and no self-serve API for individuals. Garmin's developer program is business-only and has paused all new applications. Renpho has no API at all. Building is the only path, but almost all the hard parts already exist as open-source libraries.
- **Build a local-first health ledger, not "an MCP server."** The MCP server is the thin, easy 10%. The asset is a normalised SQLite database you own, filled by decoupled daily sync jobs. Claude reads the ledger. Claude never touches Garmin or Renpho live.
- **Garmin route:** `python-garminconnect` (healthy, updated 2026-09-04, survived Garmin's March 2026 bot-blocking) as the daily feed. One-time GDPR "Export Your Data" for history. Connect Garmin → Intervals.icu on day one as free, terms-clean insurance.
- **Renpho route:** the reverse-engineered Renpho Health cloud API via `renpho-api` (PyPI 0.2.0, Aug 2026), which returns every metric with full history. In-app CSV export is the zero-risk fallback.
- **One language: Python.** Both working vendor libraries are Python. The TypeScript Garmin client is dead. Use the official MCP Python SDK or FastMCP.
- **Ship in three increments:** (1) ledger + sync CLI, (2) local stdio MCP for Claude Desktop and Claude Code with aggregates-first tools and a read-only SQL escape hatch, (3) remote Streamable HTTP + OAuth so it appears in claude.ai web and mobile as a custom connector.
- **Credentials never go into a Claude Code cloud environment.** Environment variables there are readable by anyone using the environment, and the "API credentials" proxy can attach bearer headers but cannot perform Garmin's or Renpho's password login flows. Run the real sync on a machine you control. Use the cloud sessions to write code against fixtures.
- **Repo:** start a fresh private repo. `verbose-telegram` is a Figma eDM email-design bundle and has nothing to do with this. The Default (Trusted) environment is fine for development.

---

## 2. The job to be done

You will ask Claude questions like these. Each implies specific data and specific aggregation.

| Question you will actually ask | Data needed | Aggregation needed |
|---|---|---|
| "How did I sleep this week vs. last month?" | Sleep stages, duration, sleep score, nightly HRV | 7-day and 28-day rolling means, deltas |
| "Is my HRV trending down? Am I overreaching?" | Nightly HRV, resting HR, training load, Body Battery, training readiness | Baseline (28-day) and z-score, acute:chronic load ratio |
| "Is my weight actually dropping, or is it water?" | Renpho weight, body-fat %, water %, muscle, timestamps | Exponentially smoothed trend weight, weekly slope, BIA noise caveats |
| "Do late workouts hurt my sleep?" | Activity start times, sleep score, HRV, RHR next night | Lagged correlation, n, confidence |
| "What should I do today?" | Readiness, Body Battery, sleep, yesterday's load, weight trend | A compact scorecard plus your goals/context |
| "Give me my weekly review" | All of the above | A templated prompt that pulls a fixed set of aggregates |

Metrics in scope:

- **Garmin daily wellness:** sleep stages + score, nightly HRV and HRV status, resting HR, stress, Body Battery high/low, steps, intensity minutes, training readiness, training status/load, VO2max, SpO2, respiration.
- **Garmin activities:** type, start, duration, distance, avg/max HR, training effect, load, laps (per-second streams only on demand).
- **Renpho weigh-ins:** weight, BMI, body fat %, fat-free mass, subcutaneous fat, visceral fat, water %, skeletal muscle %, muscle mass, bone mass, protein %, BMR, metabolic age, heart rate, impedance.

Success looks like: you open Claude at breakfast, ask one question, and get an answer that is numerically correct, in your units, with the caveats a good coach would add, in under ten seconds.

---

## 3. Reality check: how the data can actually be obtained

### Garmin

| Route | Metrics you get | Effort | Fragility | Terms | Verdict |
|---|---|---|---|---|---|
| Official Garmin Connect Developer Program | Everything, pushed by webhook | Months | Low | Clean | **Closed.** Business-only, requires a legal entity, and all new applications are paused with the form removed as of mid-2026. |
| `cyberjunky/python-garminconnect` (unofficial) | Everything: sleep, HRV, stress, Body Battery, RHR, VO2max, readiness, training status, activities, weight. ~144 endpoints | Days | High | Grey area | **Primary daily feed.** Rebuilt on `curl_cffi` after Garmin's 17 March 2026 TLS-fingerprinting change. 2.9k stars, pushed 2026-09-04, MFA supported, cached tokens auto-refresh. |
| GDPR "Export Your Data" zip | Full history: FIT per activity plus wellness JSON (sleep, stress, Body Battery, HRV, steps, RHR) | Days to parse | Low | Clean | **One-time backfill and disaster-recovery snapshot.** Manual request; 24 h to 30 days turnaround. |
| Intervals.icu (approved Garmin partner, free personal API key) | HRV, RHR, sleep stages, Body Battery, training readiness, steps, weight, SpO2, all activities. Stress timeline, sleep score, VO2max **unverified** | Hours to connect | Low | Clean | **Insurance and fallback.** Connect day one. No history before the connect date. Hobbyist-run service. |
| Apple Health / Health Connect hop | Steps, HR, sleep stages, SpO2, workouts, weight | Days | Medium | Clean | Loses HRV, Body Battery, readiness, stress, sleep score. Not enough for coaching. |
| Strava | Activities only | Hours | Medium | Hostile | **No.** No wellness data, API now costs money, and Strava's API agreement bans AI use and third-party MCP servers. |
| Commercial aggregators (Terra, Rook, etc.) | Depends | Weeks | High | Clean | B2B pricing, and they cannot onboard new Garmin partners while Garmin's program is paused. |

Known risk profile of the unofficial route: throttling, not bans. Observed enforcement is account-scoped 429/403 blocks lasting about an hour, occasionally up to 48 hours. No verified report of a permanent ban for personal-scale use was found. The real cost is fragility: every Garmin-side change (2023, Jan 2024, Nov 2025, Mar 2026) broke every tool at once for days to weeks. The design below turns that into "stale data" rather than "broken assistant."

Etiquette the ecosystem has converged on, which we adopt as rules: log in once and persist tokens, sync once a day after your phone syncs, randomised delays and exponential backoff on 429, backfill slowly, keep a local mirror so the LLM never queries Garmin live, and enable MFA on the Garmin account.

### Renpho

| Route | Metrics you get | Effort | Fragility | Verdict |
|---|---|---|---|---|
| Renpho Health cloud API via `renpho-api` (reverse-engineered) | All ~57 fields with full history | Hours | Medium | **Primary.** Email + password login, short-lived bearer token, no refresh token, AES-128-ECB with a static app key. Maintained PyPI package (0.2.0, 2026-08-02). Three community Renpho MCP servers already use it. |
| In-app CSV export | All app-displayed metrics for a date range | Hours | Low | **Fallback.** Manual, zero risk. Exact column schema **unverified**. |
| Apple Health / Health Connect / Google Health API | Weight, BMI, body fat %, lean mass only | Days | Low | Loses muscle, water, bone, visceral fat, BMR, metabolic age. Not enough. |
| Bluetooth-direct (`ble-scale-sync`, Home Assistant BLE) | Weight + impedance, locally computed composition | Days + hardware | Medium | Cloud-independent but needs a Pi/ESP32, model-revision roulette, and numbers that won't match the app. Only if the cloud API dies. |
| Push Renpho into Garmin Connect (FIT weight_scale upload) | Most of the panel lands in Garmin | Days | Medium | Optional nice-to-have so the Garmin app shows body comp. Not needed for Claude. |
| Aggregators | None for individuals | | | Terra deprecated Renpho and starts at ~$399/mo. |

Two checks decide the Renpho path: you must be on the **Renpho Health** app (blue icon, cloud.renpho.com), not the legacy Renpho app whose API is dead; and if the scale is Wi-Fi, readings may sit unbound until the phone app runs, so sync after the app has opened.

---

## 4. Build vs. borrow

**Borrow the libraries. Copy the patterns. Build the ledger and the tool surface.**

| Existing project | What it is | Use it? |
|---|---|---|
| `cyberjunky/python-garminconnect` | The Garmin client everything else wraps | **Yes, as a dependency.** Single point of failure for the whole ecosystem; isolate it behind a source adapter. |
| `danvaneijck/renpho-api` | Python client for the Renpho Health cloud API | **Yes, as a dependency.** Pin the version; wrap it. |
| `Taxuspt/garmin_mcp` (1.1k stars) | 110+ tool MCP wrapper over python-garminconnect, stdio/HTTP, .dxt for Claude Desktop | **Try it for 10 minutes as a taste test, then don't adopt.** It hits Garmin live from the chat (rate-limit risk, slow), holds credentials in the MCP process, offers no Renpho, no cross-device correlation, no derived metrics, and its tool count bloats context. |
| `vnglst/garmin-mcp-server` | MCP server that reads a local SQLite DB rather than Garmin live | **Copy the pattern.** This is the architecture. |
| `diegoscarabelli/garmin-health-data` | Self-contained Garmin puller into a 39-table SQLite with Cloudflare-evasion delays | **Copy the schema ideas and the backoff policy.** |
| `tcgoetz/GarminDB` | Mature local SQLite + Jupyter store | Reference for FIT parsing and daily monitoring files. Login path post-March-2026 **unverified**. |
| `a1dancole/renpho-mcp` | Remote MCP on Cloudflare Workers with OAuth, installs as a Claude custom connector on web/desktop/mobile | **Copy the remote/OAuth pattern in Phase 3.** |
| `StartupBros-com/renpho-mcp-server` | Local stdio Renpho MCP, 9 tools | Reference for tool naming and the Wi-Fi scale caveat. |
| `sirredbeard/garmin-data-export` | Dumps Garmin as LLM-friendly text | Idea source for glossary/resources. |
| Anthropic connector directory | Official connectors | Has no Garmin or Renpho. Strava has an official Claude MCP but it is activity-only and subscriber-only. |

Why not just wire Taxuspt/garmin_mcp plus a Renpho MCP into Claude Desktop and call it done? Because that gives you two silos with no shared timeline, every question becomes a live vendor call, and the first time Garmin changes its login, Claude simply stops working. The ledger fixes all three and is a few hundred lines of Python.

---

## 5. Target architecture

```mermaid
flowchart LR
  subgraph vendors [Vendors]
    G[Garmin Connect]
    R[Renpho Health cloud]
    I[Intervals.icu API]
    X[GDPR export zip]
  end
  subgraph synchost [Sync host: your laptop, Pi, or small VPS]
    S[hl sync CLI<br/>source adapters<br/>daily cron]
    DB[(SQLite ledger<br/>health.db)]
    D[Derived metrics<br/>views / nightly job]
    S --> DB --> D
  end
  subgraph serve [Serve]
    M1[MCP server, stdio<br/>read-only]
    M2[MCP server, Streamable HTTP + OAuth<br/>read-only]
  end
  G --> S
  R --> S
  I -.fallback.-> S
  X -.backfill.-> S
  DB --> M1
  DB --> M2
  M1 --> CD[Claude Desktop / Claude Code]
  M2 --> CW[claude.ai web + mobile<br/>custom connector]
```

Components:

| Component | Role | Tech |
|---|---|---|
| `hl` CLI (`hl sync garmin`, `hl sync renpho`, `hl import gdpr`, `hl status`) | Pull from sources, normalise, upsert idempotently, log every run | Python 3.12, `python-garminconnect`, `renpho-api`, `typer`, `httpx` |
| Source adapters | One class per source with `fetch(since)` and `normalise()`; swapping Garmin-unofficial for Intervals.icu is a config change | Plain Python protocol |
| Ledger | Single-file database, easy to back up, easy to inspect | SQLite (WAL mode). DuckDB optional later for analytics |
| Derived metrics | Rolling 7/28-day means, HRV baseline z-score, trend weight (EWMA), acute:chronic load ratio, sleep debt, data-quality flags | SQL views plus a nightly Python job |
| MCP server | Read-only tools, resources, prompts over the ledger | Official MCP Python SDK or FastMCP; stdio in Phase 2, Streamable HTTP + OAuth in Phase 3 |
| Scheduler | Once daily, after your morning phone sync | `launchd`/`cron` on the sync host |
| Secrets | Vendor credentials and Garmin token file | OS keychain or a `0600` file on the sync host only; never in git, never in a cloud environment |

Schema sketch (one row per day or per event, all timestamps UTC with local date stored):

- `daily_summary(date, steps, rhr, stress_avg, body_battery_high, body_battery_low, intensity_min, vo2max, training_readiness, training_status, source, synced_at)`
- `sleep(date, start, end, duration_min, deep_min, light_min, rem_min, awake_min, score, hrv_nightly_avg, hrv_status, resp_avg, spo2_avg, source)`
- `activity(id, start, type, duration_min, distance_m, avg_hr, max_hr, training_load, aerobic_te, anaerobic_te, name, source)`
- `body_composition(ts, weight_kg, bmi, fat_pct, water_pct, muscle_kg, skeletal_muscle_pct, bone_kg, visceral_fat, subq_fat_pct, protein_pct, bmr, metabolic_age, impedance, scale_user, source)`
- `sync_run(id, source, started_at, finished_at, ok, rows, error)`
- `annotation(date, kind, note)` for illness, travel, alcohol, etc. Small, but it makes the correlations honest.
- Views: `v_daily` (joins everything to one row per day), `v_trends` (rolling stats), `v_weight_trend`.

Security posture:

- MCP opens the database read-only (`mode=ro`). The sync job is the only writer.
- No vendor credentials anywhere in the MCP process. It cannot call Garmin or Renpho even if prompted to.
- Garmin token file and Renpho password live only on the sync host, `0600`, outside the repo. MFA on the Garmin account.
- Remote server (Phase 3) is single-user, OAuth-gated, HTTPS only, and returns no PII beyond your own metrics.
- Vendor text fields (activity names, notes) are user-authored and could carry injected instructions; return them as data fields in structured JSON, never concatenated into instructions.

---

## 6. The MCP tool surface

Design principle: **aggregates first, drill-down second, one escape hatch.** Every tool returns units, the date range covered, the row count, and data freshness. Default windows are small. Hard row caps. No raw dumps.

Tools (nine, not a hundred):

1. `health_overview(days=7)` → one compact scorecard: sleep, HRV vs. 28-day baseline, RHR, Body Battery, stress, readiness, training load, trend weight and body-fat trend, activity count, freshness and gaps. Answers most questions in one call.
2. `daily_metrics(start, end, metrics=[...], granularity="day"|"week")` → tabular rows, capped at 120.
3. `sleep_detail(date)` → stages, score, nightly HRV, respiration, SpO2.
4. `activities(start, end, type=None, limit=20)` and `activity_detail(id)` → summary rows; laps and HR zones on detail; per-second streams only via a future opt-in tool.
5. `body_composition(start, end)` → weigh-ins plus trend weight, weekly slope, and a BIA-noise caveat when day-to-day swings exceed the plausible range.
6. `trends(metric, window=28)` → rolling mean, slope, z-score vs. baseline, flagged anomalies.
7. `correlate(metric_a, metric_b, lag_days=0, window=90)` → Pearson and Spearman, n, and a plain-language caveat when n is small.
8. `query_sql(sql)` → read-only, `SELECT` only, statement timeout, 200-row cap. This is why you don't need tool number ten through a hundred.
9. `sync_status()` → last successful sync per source, last error, row counts.

Resources:

- `health://schema` → table and column docs so Claude writes correct SQL.
- `health://glossary` → what Body Battery, training readiness, HRV status, BIA mean, and their units.
- `health://profile` → your goals, injuries, preferences, and how you like to be coached. You edit it. This is the longitudinal context; the ledger is the memory. Don't rely on chat memory for numbers.

Prompts:

- `weekly_review` → fixed set of aggregates and a coaching template.
- `readiness_check` → today's go/no-go with reasons.
- `weight_trend_review` → trend weight, composition shifts, and what's noise.

Evaluation: a golden set of about twenty questions whose correct answers are computed deterministically from a fixture database, run as a test in Claude Code. It catches tool regressions, unit mistakes, and timezone bugs. Add a small "reasoning sanity" set (e.g. a 4% HRV dip should not be described as a crash). This is cheap and it is the difference between a demo and something you trust.

---

## 7. Phased plan with exit criteria

### Phase 0: 48-hour spikes (no product code)

Each spike is falsifiable. Run them on your own laptop, not in a cloud session.

| Spike | Pass | Fail → |
|---|---|---|
| S0 (optional, 10 min): run `Taxuspt/garmin_mcp` in Claude Desktop to feel what Garmin-in-Claude is like | You know which questions you actually ask | Nothing lost |
| S1: `pip install garminconnect curl_cffi`, log in with MFA, pull yesterday's sleep, HRV, Body Battery, RHR, steps, readiness to JSON | JSON on disk with expected fields; second run reuses cached tokens without a new login | Primary Garmin feed becomes Intervals.icu + quarterly GDPR export |
| S2: confirm you use the Renpho Health app (blue icon); `pip install renpho-api`; dump full history to CSV | ≥30 days of rows with weight, fat %, muscle, water | Primary Renpho feed becomes monthly in-app CSV export |
| S3: request the Garmin GDPR export now | Zip arrives within days | Backfill from python-garminconnect slowly, one day per request |
| S4: connect Garmin → Intervals.icu with wellness sync, create a personal API key, fetch `/wellness` for a day | HRV, RHR, sleep, Body Battery present | Insurance is weaker; note which fields are missing |
| S5: check Settings → Connectors in claude.ai for "Add custom connector" | Present on your plan | Phase 3 is deferred; Desktop and Claude Code still work |

### Phase 1: ledger + sync CLI (about one week)

Deliverables: repo skeleton, `hl` CLI, SQLite schema and migrations, Garmin and Renpho adapters with idempotent upserts and backoff, GDPR importer, derived-metric views, fixtures, tests, `hl status`.
Exit: 90 days of data in `health.db`, `hl sync` runs twice without duplicating rows, tests pass against fixtures, nothing secret in git.

### Phase 2: local MCP for Claude Desktop and Claude Code (about one week)

Deliverables: stdio MCP server with the nine tools, three resources, three prompts; registered via `claude mcp add` and `claude_desktop_config.json`; golden eval set.
Exit: `weekly_review` produces a numerically correct report you would act on, and you use it three mornings in a row. This is the magic moment. Stop and evaluate before Phase 3.

### Phase 3: always-on sync and remote access (one to two weeks)

Deliverables: scheduled daily sync on a host you control (laptop `launchd`, Raspberry Pi, or a small VPS); remote MCP over Streamable HTTP with OAuth so it appears as a custom connector in claude.ai web and mobile; HTTPS via Cloudflare Tunnel or the host's own certificate; backups of `health.db`.
Exit: ask a question from your phone at breakfast and get the same answer Desktop gives.

### Phase 4: ongoing

Coaching prompts, annotations, optional Renpho → Garmin Connect push so the Garmin app shows body composition, growing the eval set, and swapping sources when vendors break.

---

## 8. Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Garmin breaks unofficial login again | High over 12 months | Adapter interface; Intervals.icu connected from day one as fallback feed; GDPR export as backfill; the ledger and MCP never change |
| Garmin account throttled (429/403) | Medium | Once-daily sync, cached tokens, backoff, no live calls from chat; MFA enabled |
| Garmin terminates the account | Low (no verified cases found) | Keep the GDPR export; accept the residual risk consciously or switch primary to Intervals.icu |
| Renpho changes its API or tightens client validation (an April 2026 fingerprinting commit hints at this) | Medium | Pin `renpho-api`; monthly CSV export as fallback; only weigh-ins are lost, which are easy to re-import |
| Credential leakage | Low if rules followed | Secrets only on the sync host, `0600`, keychain; never in git; never in cloud environment variables; MCP process has no credentials |
| Health data exposure via remote server | Low | Single-user OAuth, HTTPS, read-only DB, no third-party hosting of the database unless encrypted at rest |
| Prompt injection through vendor text fields | Low | Structured JSON responses; text fields returned as data; no tool executes anything based on stored text |
| Bad numbers presented confidently | Medium | Golden eval set; every tool returns units, n, freshness; BIA noise caveats built into `body_composition` |
| Timezone and "which day is a night's sleep" bugs | High in v1 | Store UTC plus local date; sleep is attributed to the wake date; test it |
| Scope creep into a dashboard product | High for builders | Claude is the UI. No web dashboard in v1. |

---

## 9. What we will NOT build

- A Bluetooth bridge for the scale. Hardware, model-revision roulette, non-app-identical numbers.
- A TypeScript Garmin client. The npm one is unmaintained and cannot log in post-March-2026.
- An application to Garmin's developer program. Closed to individuals and paused anyway.
- Anything on Strava. No wellness data and a hostile API agreement.
- An aggregator integration. Wrong customer, wrong price, and Renpho is deprecated there.
- A hundred bespoke tools. Nine tools plus read-only SQL.
- Our own OAuth server before Phase 3. Local stdio needs none.
- A dashboard UI. Claude is the interface; a Jupyter notebook is enough for debugging.
- A multi-user platform. One user, one database. Multi-tenancy is a different product.

---

## 10. Claude Code on the web: repository vs. environment

Plain English, from the official docs at https://code.claude.com/docs/en/claude-code-on-the-web and https://code.claude.com/docs/en/cloud-environments:

- **Repository** is *what code the session works on.* When you start a session you pick a GitHub repo; a fresh virtual machine clones it, Claude works on a branch, and pushes that branch back. You currently have `troblemkr/verbose-telegram` attached, which is a Figma-Make eDM email-design bundle. It has nothing to do with health data. This strategy document is committed there only because that is the branch this session was given.
- **Environment** is *what the machine looks like:* the saved configuration that controls network access, environment variables, and a setup script. It is independent of any repository and is reused across repos. The onboarding **Default** environment uses **Trusted** network access: package registries (PyPI, npm), GitHub, and cloud SDK hosts, and nothing else. The four levels are None, Trusted, Full, and Custom (your own allowlist).

What you should do:

1. **Create a new private repo** for this project (for example `health-ledger`). Start future sessions there. Do not build inside `verbose-telegram`.
2. **Keep the Default environment.** Trusted access is enough to install Python packages and run tests against fixtures. This session's own proxy blocked garmin.com, renpho.com, strava.com, and intervals.icu, which confirms Trusted does not reach vendors, and that is fine.
3. **Never put Garmin or Renpho passwords in environment variables.** The docs are explicit that anyone who uses the environment can read them. The Pro/Max "API credentials" feature keeps a key outside the sandbox and attaches it as a header, but it only works for bearer-style APIs. Garmin's SSO login and Renpho's encrypted password login cannot be performed by that proxy. Intervals.icu's API key *could* be stored that way if you ever want a cloud session to read it.
4. **Run the live sync on your own machine.** Use cloud sessions to write the code, tests, and fixtures. Then either `git pull` locally, or `claude --teleport <session-id>` to pull the cloud session into your terminal and run the real sync there with your credentials.
5. **Add a `SessionStart` hook** in the new repo's `.claude/settings.json` that runs `pip install -e .` so every cloud session starts with dependencies. The docs describe this pattern.
6. **Claude Code on the web itself cannot host your MCP server.** The remote server in Phase 3 runs on your own host.

Custom connectors in claude.ai (Phase 3): from prior knowledge, custom connectors require a remote MCP server over Streamable HTTP on HTTPS with OAuth, and are available on paid plans; the help-center article was unreachable from this session, so treat plan and OAuth details as **unverified** and confirm in Settings → Connectors. The `a1dancole/renpho-mcp` project (Aug 2026) is a working example of exactly this pattern on Cloudflare Workers.

---

## 11. Decisions needed from you

Only these change the work. A recommended default is given for each.

1. **Which Renpho app?** Renpho Health (blue icon) is required for the cloud API. Default: assume Renpho Health; confirm in S2.
2. **Where does the daily sync run?** Laptop is simplest but must be awake; a Raspberry Pi or small VPS is best; GitHub Actions works but puts your Garmin password in GitHub secrets and runs from datacentre IPs Cloudflare may flag. Default: laptop for Phases 1 and 2, a Pi or VPS in Phase 3.
3. **Do you want phone access?** It doubles the plumbing (OAuth, hosting, HTTPS). Default: yes, but only after Phase 2 proves you use it.
4. **Accept the Garmin terms-of-service grey area?** Default: yes, with MFA on, once-daily sync, and Intervals.icu connected as the clean fallback. If no, the primary feed becomes Intervals.icu plus quarterly GDPR exports and you lose stress timeline and possibly sleep score.
5. **Push Renpho into Garmin Connect?** Default: no in v1.
6. **New repo name and visibility.** Default: private, `health-ledger`.

---

## 12. Sources

Garmin
- https://developer.garmin.com/gc-developer-program/program-faq/
- https://github.com/the-momentum/open-wearables/issues/1117
- https://developer.garmin.com/gc-developer-program/health-api/
- https://github.com/cyberjunky/python-garminconnect
- https://github.com/cyberjunky/python-garminconnect/issues/332
- https://github.com/cyberjunky/python-garminconnect/issues/213
- https://github.com/matin/garth/discussions/222
- https://github.com/Pythe1337N/garmin-connect
- https://github.com/diegoscarabelli/garmin-health-data
- https://github.com/tcgoetz/GarminDB
- https://github.com/Taxuspt/garmin_mcp
- https://github.com/cyberjunky/home-assistant-garmin_connect
- https://github.com/pe-st/garmin-connect-export/blob/master/README.md
- https://press.strava.com/articles/strava-launches-mcp-connector
- https://www.intervals.icu/features/open-api/
- https://www.androidcentral.com/wearables/garmin/heres-everything-garmin-will-and-wont-share-with-google-health-connect
- https://forums.garmin.com/developer/fit-sdk/f/discussion/435087/persistent-429-on-api-login-account-blocked-for-48-hours
- https://stats.training/blog/strava-official-mcp-what-about-garmin

Renpho
- https://github.com/danvaneijck/renpho-api
- https://pypi.org/project/renpho-api/
- https://github.com/a1dancole/renpho-mcp
- https://github.com/StartupBros-com/renpho-mcp-server
- https://github.com/forkerer/RenphoGarminSync-CLI
- https://github.com/neilzilla/hass-renpho
- https://github.com/antoinebou12/hass_renpho/commits/master
- https://github.com/KristianP26/ble-scale-sync
- https://github.com/ronnnnnnnnnnnnn/renpho_fitness_scale_ble
- https://github.com/oliexdev/openscale/wiki/supported-scales-in-openscale
- https://github.com/michaelmassey/aws-renpho-garmin-sync
- https://github.com/eclat-shubh/Garmin-Body-Comp-Upload
- https://github.com/a1dancole/google-health-mcp
- https://sahha.ai/integrations/renpho/
- https://tryterra.co/integrations/renpho
- https://forums.garmin.com/apps-software/mobile-apps-web/f/garmin-connect-web/429315/importing-weight-metrics-from-other-apps-into-garmin

Claude
- https://code.claude.com/docs/en/claude-code-on-the-web
- https://code.claude.com/docs/en/cloud-environments
- https://code.claude.com/docs/en/mcp
- https://platform.claude.com/docs/en/agents-and-tools/remote-mcp-servers
