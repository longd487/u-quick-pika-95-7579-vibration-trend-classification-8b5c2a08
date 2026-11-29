"""Vibration trend classification and onset estimation (make.fun program/v1).

Design:
- Level series: Q75 of the nearest 15 glitch-cleaned active log-values
  (count-based window, density-independent).  It tracks the upper
  operating level, is stable across a bimodal baseline whose mix drifts,
  and is robust to a brief restart transient (3 of 15 readings < 25%).
- Baseline level: median of DAILY level values over the first 28d,
  extended until >=10 distinct days (max 50% of span).
- Tier-1 detection: level 20% above baseline upper level, sustained.
- Tier-2: small persistent step (local jump >=8% + 21d persistence).
- Onset: walk back to the last point at/below threshold, plus +3d to undo
  the look-ahead bias of the centred window.
"""
import bisect
import json
import math
import os


def median(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return float("nan")
    m = n // 2
    if n % 2:
        return s[m]
    return 0.5 * (s[m - 1] + s[m])


def quantile(xs, q):
    s = sorted(xs)
    if not s:
        return float("nan")
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(len(s) - 1, lo + 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def upper_median(values):
    s = sorted(values)
    return median(s[len(s) // 2:])


def safe_log10(x):
    """log10 with a floor for non-positive / non-finite inputs.

    A non-positive value can only reach here if an upstream step passed
    through a corrupt sample; returning log10(1e-12) keeps the pipeline
    deterministic instead of raising ValueError inside math.log10.
    1e-12 sits far below any plausible vibration amplitude, so it
    behaves as a floor reading, never as signal.
    """
    if not (isinstance(x, (int, float)) and math.isfinite(x) and x > 0):
        return math.log10(1e-12)
    return math.log10(x)


def remove_glitches(t, v):
    n = len(v)
    out = list(v)
    for i in range(1, n - 1):
        a, b, c = v[i - 1], v[i], v[i + 1]
        if a <= 0 or b <= 0 or c <= 0:
            continue
        lo, hi = min(a, c), max(a, c)
        if hi <= 2.0 * lo and (b < 0.25 * lo or b > 4.0 * hi):
            out[i] = 0.5 * (a + c)
    return out


def upper_level(y, half_count=7, q=0.75):
    """Q75 of the nearest (2*half_count+1) readings; the window keeps its
    full size at the boundaries by extending to the other side."""
    n = len(y)
    w = 2 * half_count + 1
    out = [0.0] * n
    for i in range(n):
        lo = i - half_count
        hi = i + half_count + 1
        if lo < 0:
            hi -= lo
            lo = 0
        if hi > n:
            lo -= hi - n
            hi = n
        lo = max(0, lo)
        hi = min(n, hi)
        if hi - lo < 3:
            lo = max(0, i - 1)
            hi = min(n, i + 2)
        out[i] = quantile(y[lo:hi], q)
    return out


def classify(t, v):
    n = len(t)
    if n < 4:
        return "insufficient_data", None
    order = sorted(range(n), key=lambda i: t[i])
    t = [t[i] for i in order]
    v = [v[i] for i in order]
    # Drop readings with a non-finite timestamp or a non-finite /
    # non-positive value instead of substituting a floor value: a NaN,
    # inf, zero or negative sample carries no level information, and
    # substituting 1e-9 would inject log10(1e-9) = -9 outliers into the
    # Q75 level windows.  Dropped samples are treated as missing data;
    # the count-based windows simply use the nearest surviving readings.
    pairs = [(ti, xi) for ti, xi in zip(t, v)
             if isinstance(ti, (int, float)) and math.isfinite(ti)
             and isinstance(xi, (int, float)) and math.isfinite(xi)
             and xi > 0]
    if len(pairs) < 4:
        return "insufficient_data", None
    t = [p[0] for p in pairs]
    v = [p[1] for p in pairs]
    n = len(t)

    up = upper_median(v)
    act_hi = [i for i in range(n) if v[i] > 0.15 * up]
    act_lo = [i for i in range(n) if v[i] > 0.05 * up]
    if len(act_hi) < 15:
        return "insufficient_data", None
    if t[act_lo[-1]] - t[act_lo[0]] < 14.0:
        return "insufficient_data", None

    ai = act_hi
    ta = [t[i] for i in ai]
    va = remove_glitches(ta, [v[i] for i in ai])
    ya = [safe_log10(x) for x in va]
    m = len(ta)
    lvl = upper_level(ya)
    lvl_fast = upper_level(ya, half_count=2, q=0.75)
    t0, t1 = ta[0], ta[-1]
    span = t1 - t0

    bwin = min(28.0, 0.25 * span)
    max_win = 0.5 * span
    while bwin < max_win:
        days = {int(ta[i]) for i in range(m) if ta[i] <= t0 + bwin}
        if len(days) >= 10:
            break
        bwin += 7.0
    by_day = {}
    for i in range(m):
        if ta[i] <= t0 + bwin:
            by_day.setdefault(int(ta[i]), []).append(lvl[i])
    daily = [median(vs) for vs in by_day.values()]
    if len(daily) < 3:
        daily = lvl[:min(5, m)]
    l0 = median(daily)
    l0_lin = 10 ** l0
    thr = l0 + math.log10(1.20)

    dep = None
    for i in range(m):
        if lvl[i] > thr:
            if i + 4 < m and not all(lvl[k] > thr for k in range(i, i + 5)):
                continue
            j = bisect.bisect_right(ta, ta[i] + 14.0)
            nxt = lvl[i:j] if j > i else lvl[i:i + 1]
            ok = False
            if len(nxt) >= 3 and median(nxt) > thr:
                ok = True
            if len(nxt) < 3 and len(nxt) >= 1 and min(nxt) > thr:
                ok = True
            if ok:
                if m - i >= 7 and ta[-1] - ta[i] >= 14.0:
                    dep = i
                    break
                break

    if dep is None:
        for i in range(5, m - 5):
            pre = median(lvl[max(0, i - 5):i])
            post = median(lvl[i:i + 5])
            if post - pre < math.log10(1.08):
                continue
            j = bisect.bisect_right(ta, ta[i] + 21.0)
            nxt = lvl[i:j]
            if len(nxt) >= 3 and median(nxt) > pre + math.log10(1.08):
                # no-return: the level must stay above the halfway point
                # for >=80% of the remaining readings (a step persists;
                # a cycle or drift returns).
                half = pre + 0.5 * (post - pre)
                rest = lvl[i:]
                if rest and sum(1 for x in rest if x > half) >= 0.8 * len(rest):
                    dep = i
                    break

    if dep is None:
        return "no_change", None

    dep_t = ta[dep]
    k = dep
    floor_t = dep_t - 7.0
    while k > 0 and lvl[k - 1] > thr and ta[k - 1] >= floor_t:
        k -= 1
    onset = 0.5 * (ta[k - 1] + ta[k]) if k > 0 else ta[dep]
    onset = onset + 3.0
    onset = min(max(onset, t[0]), t[-1])

    post_idx = [i for i in range(m) if ta[i] >= onset]
    post_span = ta[post_idx[-1]] - ta[post_idx[0]] if post_idx else 0.0
    # Rule C: the departure is only at the tail (onset within the last 7
    # days) with fewer than 7 elevated readings -> insufficient data.
    if t1 - onset < 7.0:
        n_elev = sum(1 for i in post_idx if lvl[i] > thr)
        if n_elev < 7:
            return "insufficient_data", None
    if len(post_idx) < 7 or post_span < 14.0:
        oi = bisect.bisect_left(ta, onset)
        pre_last = ta[oi - 1] if oi > 0 else None
        if pre_last is not None and 2 <= len(post_idx) <= 5:
            mid = 0.5 * (pre_last + onset)
            if ta[-1] - mid < 7.0:
                return "insufficient_data", None
        return "no_change", None

    oi = bisect.bisect_left(ta, onset)
    pre_lo = bisect.bisect_left(ta, onset - 21.0)
    pre_med = median(lvl[pre_lo:oi]) if oi > pre_lo else l0
    pre_lin = 10 ** pre_med
    post_lvl = lvl[oi:]
    # Spike test on the FAST level (Q75 of 5 readings): a brief spike is
    # diluted in the 15-reading level window, but the fast level tracks it.
    # Use the fast level's peak, its median over the last third (end), and
    # the fast level's pre-onset median.
    post_fast = lvl_fast[oi:]
    peak_fast = max(post_fast) if post_fast else 0.0
    peak_i = oi + post_fast.index(peak_fast) if post_fast else oi
    peak_lin = 10 ** peak_fast
    pre_fast = median(lvl_fast[pre_lo:oi]) if oi > pre_lo else l0
    pre_fast_lin = 10 ** pre_fast
    pt0, pt1 = ta[oi], ta[-1]
    pspan = pt1 - pt0
    third = pspan / 3.0
    last_idx = [j for j in range(len(post_lvl)) if ta[oi + j] >= pt1 - third]
    last_fast = [lvl_fast[oi + j] for j in range(len(post_fast))
                 if ta[oi + j] >= pt1 - third]
    end_lin = 10 ** median(last_fast) if last_fast else 10 ** post_fast[-1]
    if peak_lin - pre_fast_lin > 0:
        recovery = (peak_lin - end_lin) / (peak_lin - pre_fast_lin)
        # A spike is a multi-reading, multi-day elevation (not a 1-2
        # reading restart transient): >=3 fast-level readings above
        # 1.5x the pre level, spanning >=2 days.
        spike_thr = pre_fast + math.log10(1.5)
        spike_idx = [j for j in range(len(post_fast))
                     if lvl_fast[oi + j] > spike_thr]
        spike_span = (ta[oi + spike_idx[-1]] - ta[oi + spike_idx[0]]
                      if len(spike_idx) >= 2 else 0.0)
        if (recovery >= 0.5 and ta[peak_i] <= pt0 + 2.0 * third
                and len(spike_idx) >= 3 and spike_span >= 2.0):
            return "spike_recovery", round(onset, 4)
    first_idx = [j for j in range(len(post_lvl)) if ta[oi + j] <= pt0 + third]
    first_med = median([post_lvl[j] for j in first_idx]) if first_idx else post_lvl[0]
    last_med = median([post_lvl[j] for j in last_idx]) if last_idx else post_lvl[-1]
    if last_med - first_med >= 0.10:
        return "sustained_rise", round(onset, 4)
    return "step_stable", round(onset, 4)


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    for name in sorted(os.listdir(in_dir)):
        if not name.endswith(".in"):
            continue
        stem = name[:-3]
        try:
            with open(os.path.join(in_dir, name), "r", encoding="utf-8") as f:
                data = json.load(f)
            label, onset = classify(data["timestamps"], data["values"])
        except Exception:
            label, onset = "no_change", None
        with open(os.path.join(out_dir, stem + ".out"), "w",
                  encoding="utf-8") as f:
            f.write(json.dumps({"label": label, "onset_time": onset}) + "\n")


if __name__ == "__main__":
    main()
