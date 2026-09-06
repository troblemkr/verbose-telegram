# Glossary and interpretation notes

All values are metric. Dates are local calendar dates. A night of sleep is
attributed to the date you woke up.

## Garmin
- **HRV (ms)**: nightly average heart-rate variability (RMSSD). Higher generally means
  better recovery. Day-to-day noise is large; compare a 7-day mean to the 28-day baseline.
  A drop of more than ~10% below baseline for several days is meaningful; a one-night dip is not.
- **hrv_status**: Garmin's own label (BALANCED, LOW, UNBALANCED, POOR) relative to your baseline.
- **Resting heart rate (bpm)**: lowest sustained HR, usually during sleep. Rising RHR with falling HRV
  suggests fatigue, illness, alcohol, or heat.
- **Stress (0-100)**: Garmin's all-day stress estimate from HRV. 0-25 rest, 26-50 low, 51-75 medium, 76-100 high.
- **Body Battery (0-100)**: Garmin's energy estimate. `high` is how much you recharged overnight,
  `low` is how far you drained during the day.
- **Sleep score (0-100)**: Garmin's composite. 90+ excellent, 80-89 good, 60-79 fair, <60 poor.
- **Training readiness (0-100)**: Garmin's composite of sleep, recovery time, HRV status, acute load,
  sleep history and stress history.
- **Training load / aerobic TE / anaerobic TE**: per-activity load (EPOC-based, arbitrary units) and
  Training Effect 0-5 (3.0+ = improving, 4.0+ = highly improving, 5.0 = overreaching).
- **acwr**: acute (7-day) to chronic (28-day) load ratio. Roughly 0.8-1.3 is the "sweet spot";
  above ~1.5 raises injury risk. Treat as a heuristic, not a law.
- **VO2max (ml/kg/min)**: Garmin's estimate, updates slowly. Only trends over weeks matter.

## Renpho (bio-impedance scale)
- **Weight (kg)**: the only directly measured value. Daily swings of ±1 kg are water, glycogen and gut
  contents, not fat. Use `trend weight` (an exponentially smoothed average) for progress.
- **Body fat %, muscle, water %, bone, visceral fat, BMR, metabolic age, protein**: all are estimates
  computed from weight, height, age, sex and electrical impedance. They are consistent enough to track
  trends over weeks under the same conditions (same time of day, hydration, before eating), but a
  single reading is not precise. Do not over-interpret day-to-day changes.
- **Visceral fat** is a unitless level (Renpho scale ~1-59; under 10 is considered healthy by Renpho).

## Derived metrics in this ledger
- **7-day / 28-day mean**: simple means over calendar-day windows.
- **z-score vs baseline**: (today - 28-day mean) / 28-day standard deviation. |z| > 2 is unusual.
- **Trend weight**: exponentially weighted moving average of daily weight with alpha 0.1
  (the "Hacker's Diet" method). Slope is reported in kg per week.
- **Correlation**: Pearson and Spearman over aligned days, with optional lag (metric B shifted forward
  by N days). Correlation is not causation, and n < 20 is weak evidence.
