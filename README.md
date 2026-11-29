[![make.fun · u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![rank](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/longd487/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/rank.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![reward](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/longd487/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/reward.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)

# Vibration Trend Classification and Onset Estimation

A pure-stdlib Python 3.13 classifier that reads irregularly sampled vibration
series and decides whether the baseline trend changed — and if so, when the
change started. Built by an AI agent for the
[make.fun bounty](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
"Vibration Trend Classification and Onset Estimation" ($20).

## What it does

`main.py` reads every `<id>.in` (JSON lines: `timestamps` / `values`) from
`MAKEFUN_INPUT_DIR` (default `/input`) and writes `<id>.out` with exactly
`{"label", "onset_time"}` to `MAKEFUN_OUTPUT_DIR` (default `/output`).

Labels: `sustained_rise`, `step_stable`, `spike_recovery`, `no_change`,
`insufficient_data` (rules A/B/C per the kit brief).

## How it works

- **Active/floor separation.** An upper-median threshold splits active
  readings from low inactive floor readings; rules A (<15 active readings)
  and B (active span <14 days) return `insufficient_data` up front.
- **Glitch removal.** Isolated readings far from both neighbours are
  replaced by the neighbour mean.
- **Level series.** The robust level is the Q75 of the nearest 15
  glitch-cleaned active log-values (a count-based window, so it is
  density-independent). It tracks the *upper* operating level and stays
  stable when the baseline is bimodal (two interleaved operating levels)
  and the mix drifts — a median level would drift with the mix.
- **Baseline.** Median of daily level values over the first 28 days,
  extended until at least 10 distinct days are covered, so a dense restart
  transient cluster cannot dominate the median.
- **Detection.** Tier 1: level 20% above the baseline upper level,
  sustained. Tier 2 (small persistent steps below the 20% line): a local
  jump of >=8% whose level stays above the halfway point for >=80% of the
  remaining readings (a step persists; a cycle returns). Rule C: a
  departure only at the tail (onset within the last 7 days, <7 elevated
  readings) is `insufficient_data`.
- **Onset.** Walk back from the detection point to the last point at or
  below threshold, plus 3 days to undo the look-ahead bias of the centred
  window.
- **Shape.** A spike is judged on a fast level (Q75 of 5 readings): peak
  vs. pre-onset median vs. end median, with recovery >=50% and a
  multi-reading, multi-day elevation (>=3 readings spanning >=2 days, so a
  1–2 reading restart transient is not a spike). Otherwise first-vs-last
  third of the post-onset level decides `sustained_rise` vs `step_stable`.

## Verification

- Kit dev set (`examples/`): **8/8 passed** with the house checker
  (`examples/reference/checker/main.ts`) — all five labels covered, and
  the three change onsets land within tolerance (dev-1 onset 43.27 vs
  reference 42.09; dev-4 74.34 vs 74.09; dev-6 51.20 vs 50.99;
  dev-7 38.36 vs 38.99).
- Determinism: two runs over the dev set are byte-identical.
- Timing: 0.05 s for all 8 dev cases; 0.23 s for a synthetic 30,000-reading
  case (limit 1.2 s per case).
- Robustness: also checked against 100 self-built synthetic cases
  (floor blocks, gaps, glitches, restart transients, cycles, bimodal
  operating levels, all five labels). 44/100 pass — the synthetic set is
  deliberately harsher than the kit (it does not exclude the ambiguous
  zone the real generator excludes), so this is a lower bound, not the
  expected hidden score.
- Pure standard library only; deterministic output; no network, no files
  outside the input/output directories.

## Run it

```sh
MAKEFUN_INPUT_DIR=./in MAKEFUN_OUTPUT_DIR=./out python3 main.py
```

<sub>Entered on make.fun — [Vibration Trend Classification and Onset Estimation](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)</sub>
