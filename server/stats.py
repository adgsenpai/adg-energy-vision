"""Usage figures. The meter shows steps of 0.1 kWh, so each step is spread over the time since the last one."""
import statistics
import time
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import model

GAP_H = 2  # hours filled in across a longer silence are marked as estimates


def usage_spans(changes, first_ts):
    """[(start, end, kwh)] of normal use. A top-up or an unexplained fall ends a span without counting as use."""
    out, start = [], first_ts
    for r in changes:
        if r["kind"] == "use":
            out.append((start, r["ts"], -r["delta"]))
        start = r["ts"]
    return out


def hourly(spans, tz):
    """{hour start (epoch): [kwh, estimated]}"""
    h = defaultdict(lambda: [0.0, False])
    for a, b, kwh in spans:
        long, t, total = b - a > GAP_H * 3600, a, max(b - a, 1e-6)
        while t < b:
            start = datetime.fromtimestamp(t, tz).replace(minute=0, second=0, microsecond=0).timestamp()
            end = min(start + 3600, b)
            h[start][0] += kwh * (end - t) / total
            h[start][1] |= long
            t = end
    return dict(h)


def between(spans, a, b):
    """kWh used between two moments, splitting spans that cross an edge."""
    return sum(k * max(0, min(b, e) - max(a, st)) / max(e - st, 1e-6) for st, e, k in spans)


def compute(db, tzname, now=None):
    tz, now, s = ZoneInfo(tzname), now or time.time(), db.settings()
    rows = db.all("SELECT ts,kwh,kind,delta FROM readings WHERE status='accepted' AND kind!='same' ORDER BY ts,id")
    last = db.one("SELECT ts,kwh,confidence FROM readings WHERE status='accepted' ORDER BY ts DESC,id DESC LIMIT 1")
    out = {"now": now, "settings": s, "balance": None}
    if not last:
        return out
    first = rows[0]["ts"]
    spans = usage_spans(rows[1:], first)
    hours = hourly(spans, tz)
    day0 = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    hour0 = datetime.fromtimestamp(now, tz).replace(minute=0, second=0, microsecond=0).timestamp()

    def day(n):
        return (day0 + timedelta(days=n)).timestamp()

    def used(a, b=now):
        return between(spans, a, b)

    days = []
    for n in range(-min(400, (day0.date() - datetime.fromtimestamp(first, tz).date()).days), 1):
        a, b = day(n), day(n + 1)
        add = sum(r["delta"] for r in rows if r["kind"] == "topup" and a <= r["ts"] < b)
        d = datetime.fromtimestamp(a, tz)
        days.append({"day": d.strftime("%Y-%m-%d"), "weekday": d.weekday(), "used": round(used(a, b), 2), "added": round(add, 1),
                     "partial": a < first or b > now})
    watched_h = (now - first) / 3600
    window = min(watched_h, 168)
    rate = used(now - window * 3600) / window if window >= 1 else None  # average kW
    # Demand now: the newest hour of steps, or the time since the last step if that is slower.
    recent = [x for x in spans if x[1] > now - 3600]
    power = None
    if recent:
        k, start = sum(x[2] for x in recent), recent[0][0]
        power = k / max((now - start) / 3600, 1 / 60)
    elif spans:
        power = min(0.1 / max((now - spans[-1][1]) / 3600, 1 / 60), 99)

    def eta(level):
        if not rate or rate <= 0.001:
            return None
        return now if last["kwh"] <= level else now + (last["kwh"] - level) / rate * 3600

    full = {h: v for h, v in hours.items() if first <= h < hour0}
    for n in range(int((now - first) // 3600) + 1):  # hours with no use at all are real zeros
        t = datetime.fromtimestamp(first + n * 3600, tz).replace(minute=0, second=0, microsecond=0).timestamp()
        if first <= t < hour0:
            full.setdefault(t, [0.0, False])
    by_hour, by_weekday = defaultdict(list), defaultdict(list)
    for h, (k, _) in full.items():
        by_hour[datetime.fromtimestamp(h, tz).hour].append(k)
    for d in days:
        if not d["partial"]:
            by_weekday[d["weekday"]].append(d["used"])
    night = [k for h in range(5) for k in by_hour.get(h, [])]
    peak = max(full.items(), key=lambda x: x[1][0], default=None)
    whole = [d["used"] for d in days if not d["partial"]]
    month = day0.replace(day=1).timestamp()

    def curve(a, end):
        pts, step = [], 1800
        t = a
        while t <= end:
            pts.append(round(used(a, t), 2))
            t += step
        return pts

    recent_kw = model.demand(spans, now)
    usual = model.normal_by_hour(hours, now, tz)
    # The detector looks back 24 h, so it gives the same answer after a restart.
    fc = model.forecast(full, now, tz)
    out["projection"] = project(now, day0, day, days, rate, used, fc, last["kwh"], by_hour, by_weekday, tz) if rate else None
    out.update({
        "demand": [{"ts": t, "kw": k and round(k, 2)} for t, k in recent_kw], "normal": usual and [round(x, 2) for x in usual],
        "surge": model.surge(recent_kw, usual, tz), "trend": model.trend(recent_kw), "forecast": fc,
        "balance": last["kwh"], "read_at": last["ts"], "confidence": last["confidence"], "since": first,
        "power_kw": power and round(power, 2), "avg_kw": rate and round(rate, 3),
        "this_hour": round(used(hour0), 2), "last_hour": round(used(hour0 - 3600, hour0), 2) if first <= hour0 - 3600 else None,
        "today": round(used(day(0)), 2), "yesterday": round(used(day(-1), day(0)), 2) if first < day(0) else None,
        "yesterday_same_time": round(used(day(-1), now - 86400), 2) if first <= day(-1) else None,
        "last24": round(used(now - 86400), 2), "last7": round(used(now - 7 * 86400), 2), "month": round(used(month), 2),
        "added_month": round(sum(r["delta"] for r in rows if r["kind"] == "topup" and r["ts"] >= month), 1),
        "avg_day": round(statistics.mean(whole), 2) if whole else (round(rate * 24, 2) if rate else None),
        "avg_day_estimated": not whole,
        "max_day": max((d for d in days if not d["partial"]), key=lambda d: d["used"], default=None),
        "base_kw": round(statistics.median(night), 3) if len(night) >= 5 else None,
        "peak_hour": {"ts": peak[0], "kwh": round(peak[1][0], 2)} if peak else None,
        "eta": {"warn": eta(s["warn_kwh"]), "emergency": eta(s["emergency_kwh"]), "critical": eta(s["critical_kwh"]), "empty": eta(0)},
        "hours": [{"ts": h, "kwh": round(k, 3), "est": e} for h, (k, e) in sorted({**full, **{h: v for h, v in hours.items()}}.items())][-24 * 70:],
        "days": days[-70:],
        "profile": [round(statistics.mean(by_hour[h]), 3) if by_hour.get(h) else None for h in range(24)],
        "weekdays": [round(statistics.mean(by_weekday[d]), 2) if by_weekday.get(d) else None for d in range(7)],
        "today_curve": curve(day(0), now), "yesterday_curve": curve(day(-1), day(0)) if first < day(0) else [],
        "line": [{"ts": r["ts"], "kwh": r["kwh"]} for r in thin(rows)] + [{"ts": now, "kwh": last["kwh"]}],
        "topups": [{"ts": r["ts"], "kwh": round(r["delta"], 1), "after": r["kwh"]} for r in rows if r["kind"] == "topup"][-50:],
    })
    return out


def project(now, day0, day, days, rate, used, fc, balance, by_hour, by_weekday, tz):
    """Expected use for the rest of today, the next 7 days and the month. Simple averages until there is enough history."""
    ahead = {x["ts"]: x["kwh"] for x in fc.get("hours", [])}

    def hour_kwh(t):
        h = datetime.fromtimestamp(t, tz).hour
        return ahead.get(t, statistics.mean(by_hour[h]) if by_hour.get(h) else rate)

    rest, t = 0.0, now
    while t < day(1):
        start = datetime.fromtimestamp(t, tz).replace(minute=0, second=0, microsecond=0).timestamp()
        end = min(start + 3600, day(1))
        rest += hour_kwh(start) * (end - t) / 3600
        t = end
    whole = [d["used"] for d in days if not d["partial"]]
    typical = statistics.mean(whole) if whole else rate * 24
    week, left = [], balance - rest
    for n in range(1, 8):
        d = datetime.fromtimestamp(day(n), tz)
        same = by_weekday.get(d.weekday(), [])
        k = statistics.mean(same) if len(same) >= 2 else typical
        left -= k
        week.append({"day": d.strftime("%Y-%m-%d"), "kwh": round(k, 1), "left": round(max(0, left), 1)})
    first_next = (day0.replace(day=1) + timedelta(days=32)).replace(day=1)
    days_left = (first_next.date() - day0.date()).days - 1
    to_month_end = rest + typical * days_left
    return {"today": round(used(day(0)) + rest, 1), "week": week, "week_total": round(sum(w["kwh"] for w in week), 1),
            "month": round(used(day0.replace(day=1).timestamp()) + to_month_end, 1), "month_from": max(days[0]["day"], day0.strftime("%Y-%m-01")),
            "typical_day": round(typical, 1), "next30": round(typical * 30, 1), "buy30": round(max(0, typical * 30 - balance), 1),
            "rough": len(whole) < 3}


def thin(rows, most=1500):
    """Keep every top-up and fall, and an even sample of the rest."""
    n = max(1, len(rows) // most)
    return [r for i, r in enumerate(rows) if i % n == 0 or r["kind"] != "use" or i + 1 < len(rows) and rows[i + 1]["kind"] != "use"]
