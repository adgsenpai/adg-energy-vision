"""Demand from the falling balance, a detector for unusually high use, and an hourly forecast.

Demand is the derivative of the balance: power = -d(balance)/dt. The meter only moves in 0.1 kWh steps, so each step
gives one average-power sample over the time since the step before it.
"""
import math
import statistics
import time
from collections import defaultdict
from datetime import datetime

import numpy as np

MIN_HISTORY_H = 6      # before the detector says anything
FORECAST_HISTORY = 72  # full hours before the forecast is trained


def demand(spans, now, bin_s=300, hours=24):
    """[(time, kW)] every five minutes. While the meter waits for its next step, demand can only be lower than 0.1 kWh over the wait."""
    if not spans:
        return []
    start = max(spans[0][0], now - hours * 3600)
    out, t, i = [], start, 0
    while t < now:
        mid = min(t + bin_s / 2, now)
        while i < len(spans) and spans[i][1] < mid:
            i += 1
        if i < len(spans) and spans[i][0] <= mid:
            a, b, k = spans[i]
            out.append((t, k / max((b - a) / 3600, 1 / 120)))
        elif i >= len(spans):
            waited = max((now - spans[-1][1]) / 3600, 1 / 120)
            last = spans[-1][2] / max((spans[-1][1] - spans[-1][0]) / 3600, 1 / 120)
            out.append((t, min(last, 0.1 / waited)))
        else:
            out.append((t, None))  # a top-up or gap: unknown
        t += bin_s
    return out


def normal_by_hour(hours, now, tz):
    """Usual kW for each hour of the day: the median of that hour and its neighbours. Falls back to the overall median."""
    seen = defaultdict(list)
    for h, (k, est) in hours.items():
        if h + 3600 <= now and not est:
            seen[datetime.fromtimestamp(h, tz).hour].append(k)
    everything = [k for v in seen.values() for k in v]
    if len(everything) < MIN_HISTORY_H:
        return None
    overall = statistics.median(everything)
    out = []
    for h in range(24):
        near = [k for d in (-1, 0, 1) for k in seen.get((h + d) % 24, [])]
        out.append(statistics.median(near) if len(near) >= 6 else overall)
    return out


def surge(series, normal, tz):
    """CUSUM on log(demand / normal). It fills faster the further above normal you are, and drains when use drops.
    Returns (active, since, kW now, normal kW now)."""
    if normal is None or not series:
        return None
    level, active, since = 0.0, False, None
    for t, kw in series:
        if kw is None:
            continue
        usual = max(normal[datetime.fromtimestamp(t, tz).hour], 0.3)
        over = kw > usual + 0.8
        level = min(12.0, max(0.0, level + 5 * (math.log(max(kw, 0.02) / usual) - 0.35))) if over or level else 0.0
        if not active and level >= 6 and over:
            active, since = True, t
        elif active and level <= 1:
            active, since = False, None
    t, kw = next(((t, k) for t, k in reversed(series) if k is not None), (None, None))
    if t is None:
        return None
    return {"active": active, "since": since, "kw": round(kw, 2), "normal": round(max(normal[datetime.fromtimestamp(t, tz).hour], 0.0), 2)}


def trend(series):
    """Is demand rising or falling? The last 15 minutes against the 45 before."""
    v = [k for _, k in series if k is not None]
    if len(v) < 12:
        return None
    a, b = statistics.mean(v[-12:-3]), statistics.mean(v[-3:])
    return "rising" if b > 1.3 * a + 0.1 else "falling" if b < 0.7 * a - 0.1 else "steady"


def _features(ts, day_ago, usual, tz):
    d = datetime.fromtimestamp(ts, tz)
    w = 2 * math.pi * d.hour / 24
    return [1.0, *(f(n * w) for n in (1, 2, 3) for f in (math.sin, math.cos)), float(d.weekday() >= 5), day_ago, usual]


def forecast(hours, now, tz, ahead=24):
    """Ridge regression on time of day, weekend, the same hour yesterday and the usual use for that hour.
    The newest quarter of the data is held out. If the model does not beat the plain hourly average there, the average is used."""
    hour0 = datetime.fromtimestamp(now, tz).replace(minute=0, second=0, microsecond=0).timestamp()
    past = sorted((h, k) for h, (k, _) in hours.items() if h < hour0)
    if len(past) < FORECAST_HISTORY:
        return {"ready": False, "have": len(past), "need": FORECAST_HISTORY}
    known = dict(past)

    def averages(rows):
        m = defaultdict(list)
        for h, k in rows:
            m[datetime.fromtimestamp(h, tz).hour].append(k)
        every = statistics.mean(k for _, k in rows)
        return lambda t: statistics.mean(m.get(datetime.fromtimestamp(t, tz).hour) or [every])

    def fit(rows):
        avg = averages(rows)
        use = [(h, k) for h, k in rows if h - 86400 in known]
        x = np.array([_features(h, known[h - 86400], avg(h), tz) for h, _ in use])
        y = np.array([k for _, k in use])
        penalty = np.eye(x.shape[1])
        penalty[0, 0] = 0
        w = np.linalg.solve(x.T @ x + penalty, x.T @ y)
        return avg, lambda t, before: max(0.0, float(np.dot(w, _features(t, before, avg(t), tz))))

    cut = int(len(past) * 0.75)
    avg, model = fit(past[:cut])
    test = [(h, k) for h, k in past[cut:] if h - 86400 in known]
    err_model = statistics.mean(abs(model(h, known[h - 86400]) - k) for h, k in test)
    err_avg = statistics.mean(abs(avg(h) - k) for h, k in test)
    avg, model = fit(past)
    better = err_model < err_avg
    out = []
    for n in range(1, ahead + 1):
        t = hour0 + n * 3600
        k = model(t, known.get(t - 86400, avg(t))) if better else avg(t)
        out.append({"ts": t, "kwh": round(k, 3)})
    return {"ready": True, "hours": out, "used": "ridge regression" if better else "hourly average", "trained_on": len(past), "tested_on": len(test),
            "error": round(err_model if better else err_avg, 3), "error_average": round(err_avg, 3), "error_model": round(err_model, 3), "made": time.time()}
