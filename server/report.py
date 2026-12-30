"""Daily, weekly and monthly reports: the figures, a PDF and the rows for the email."""
import io
import statistics
import time
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from . import stats

KINDS = ("daily", "weekly", "monthly")
INK, GREY, LINE, BLUE, DARK, GOLD = map(HexColor, ("#191c1f", "#5c656e", "#dfe3e7", "#2370cd", "#0c0f12", "#ffc83d"))


def period(kind, now, tz, back=1):
    """(start, end) as local datetimes. back=1 is the last full day, Monday-to-Sunday week or month; 0 is the current one."""
    day = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    if kind == "daily":
        a = day - timedelta(days=back)
        return a, a + timedelta(days=1)
    if kind == "weekly":
        a = day - timedelta(days=day.weekday() + 7 * back)
        return a, a + timedelta(days=7)
    a = day.replace(day=1)
    for _ in range(back):
        a = (a - timedelta(days=1)).replace(day=1)
    return a, (a + timedelta(days=32)).replace(day=1)


def collect(db, tzname, kind, back=1, now=None):
    """Figures for one period, or None if there are no readings in it."""
    tz, now = ZoneInfo(tzname), now or time.time()
    first, last = period(kind, now, tz, back)
    a, b = first.timestamp(), last.timestamp()
    rows = db.all("SELECT ts,kwh,kind,delta FROM readings WHERE status='accepted' AND kind!='same' ORDER BY ts,id")
    if not rows or rows[0]["ts"] >= min(b, now):
        return None
    since = rows[0]["ts"]
    start, end = max(a, since), min(b, now)
    spans = stats.usage_spans(rows[1:], since)
    used, watched = stats.between(spans, start, end), (end - start) / 3600
    hours = {h: stats.between(spans, max(h, start), min(h + 3600, end)) for h in (a + 3600 * n for n in range(round((b - a) / 3600))) if h + 3600 > start and h < end}
    by_hour = defaultdict(list)
    for h, k in hours.items():
        if h >= start and h + 3600 <= end:
            by_hour[datetime.fromtimestamp(h, tz).hour].append(k)
    if kind == "daily":
        bars = [(f"{n:02d}", hours.get(a + 3600 * n)) for n in range(24)]
    else:
        bars, d = [], first
        while d < last:
            s, e = d.timestamp(), (d + timedelta(days=1)).timestamp()
            bars.append((d.strftime("%a %d") if kind == "weekly" else str(d.day), stats.between(spans, max(s, start), min(e, end)) if e > start and s < end else None))
            d += timedelta(days=1)
    before = None
    pa, _ = period(kind, now, tz, back + 1)
    if since <= pa.timestamp() and start == a:
        before = stats.between(spans, pa.timestamp(), min(pa.timestamp() + (end - a), a))
    left = [r for r in rows if r["ts"] <= end]
    peak = max(hours.items(), key=lambda x: x[1])
    price = db.settings()["tariff"]
    title = {"daily": f"{first:%A}, {first.day} {first:%B %Y}", "weekly": f"{first.day} {first:%B} to {(last - timedelta(days=1)).day} {last - timedelta(days=1):%B %Y}", "monthly": f"{first:%B %Y}"}[kind]
    return {
        "kind": kind, "title": title, "start": a, "end": b, "used": used, "per_hour": used / watched if watched >= 0.5 else None,
        "per_day": used / watched * 24 if watched >= 24 else None, "cost": used * price if price else None, "price": price, "before": before,
        "balance": left[-1]["kwh"], "peak": peak if peak[1] > 0 else None, "bars": bars,
        "profile": [(f"{h:02d}", statistics.mean(by_hour[h]) if by_hour.get(h) else None) for h in range(24)],
        "partial": f"Readings cover {when(start, tz)} to {when(end, tz)} only." if start > a + 60 or end < b - 60 else "",
        "topups": [(when(r["ts"], tz), r["delta"]) for r in rows if r["kind"] == "topup" and start <= r["ts"] < end],
        "alerts": [(when(e["ts"], tz), e["title"]) for e in db.all("SELECT ts,title FROM events WHERE severity NOT IN ('info','good') AND kind!='test' AND ts>=? AND ts<? ORDER BY ts", start, end)],
        "photos": db.one("SELECT count(*) n, coalesce(sum(ok),0) ok FROM camera WHERE ts>=? AND ts<?", start, end), "tz": tz, "made": when(now, tz)}


def when(ts, tz):
    return f"{datetime.fromtimestamp(ts, tz):%a %d %b, %H:%M}"


def facts(r):
    """[(label, value)] for the email and the boxes on the PDF."""
    name = {"daily": "day", "weekly": "week", "monthly": "month"}[r["kind"]]
    out = [("Used", f"{r['used']:.1f} kWh"), ("Average per hour", f"{r['per_hour']:.2f} kWh" if r["per_hour"] is not None else "-")]
    if r["kind"] != "daily":
        out.append(("Average per day", f"{r['per_day']:.1f} kWh" if r["per_day"] is not None else "-"))
    if r["peak"]:
        t = datetime.fromtimestamp(r["peak"][0], r["tz"])
        out.append(("Busiest hour", f"{r['peak'][1]:.2f} kWh, {t:%H:%M}" + ("" if r["kind"] == "daily" else f" {t:%a %d %b}")))
    if r["cost"] is not None:
        out.append(("Cost", f"R {r['cost']:.2f}"))
    if r["before"]:
        out.append((f"Against the {name} before", f"{(r['used'] / r['before'] - 1) * 100:+.0f}%"))
    out.append(("Topped up", f"{sum(k for _, k in r['topups']):.1f} kWh" if r["topups"] else "Nothing"))
    out.append(("Electricity left", f"{r['balance']:.1f} kWh"))
    return out


def _bars(c, x, y, w, h, data):
    top = max([v for _, v in data if v is not None] + [0.1])
    step = next(s for s in (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1e9) if top / s <= 5)
    lines = int(top / step + 0.999)
    scale = h / (lines * step)
    c.setFont("Helvetica", 8)
    for i in range(lines + 1):
        c.setStrokeColor(LINE)
        c.setLineWidth(0.6)
        c.line(x, y + i * step * scale, x + w, y + i * step * scale)
        c.setFillColor(GREY)
        c.drawRightString(x - 5, y + i * step * scale - 3, f"{i * step:.2f}" if step < 0.1 else f"{i * step:.1f}" if step < 1 else f"{i * step:.0f}")
    slot = w / len(data)
    for i, (label, v) in enumerate(data):
        mid = x + slot * (i + 0.5)
        if v:
            bw, bh = min(slot * 0.72, 34), v * scale
            c.setFillColor(BLUE)
            c.rect(mid - bw / 2, y, bw, bh, stroke=0, fill=1)
            if len(data) <= 7:
                c.setFillColor(INK)
                c.drawCentredString(mid, y + bh + 4, f"{v:.1f}")
        c.setFillColor(GREY)
        if len(data) <= 24 or i % 2 == 0:
            c.drawCentredString(mid, y - 12, label)


def pdf(r, demo=False):
    buf, (w, h), m = io.BytesIO(), A4, 42
    c = Canvas(buf, pagesize=A4, pageCompression=1)
    name = r["kind"].capitalize() + " electricity report"
    c.setTitle(f"{name}: {r['title']}")
    c.setAuthor("ADG Energy Vision")
    c.setFillColor(DARK)
    c.rect(0, h - 96, w, 96, stroke=0, fill=1)
    c.setFillColor(GOLD)
    p = c.beginPath()
    for i, (px, py) in enumerate(((15, 0), (0, -23), (9, -23), (6, -40), (24, -15), (13, -15))):
        (p.lineTo if i else p.moveTo)(m + px, h - 28 + py)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(HexColor("#ffffff"))
    c.setFont("Helvetica-Bold", 20)
    c.drawString(m + 40, h - 47, name)
    c.setFont("Helvetica", 12)
    c.drawString(m + 40, h - 66, r["title"] + (" (made-up demo data)" if demo else ""))
    y = h - 122
    if r["partial"]:
        c.setFillColor(GREY)
        c.setFont("Helvetica-Oblique", 10)
        c.drawString(m, y, r["partial"])
        y -= 16
    f, cols = facts(r), 4
    bw = (w - 2 * m - 10 * (cols - 1)) / cols
    for i, (k, v) in enumerate(f):
        bx, by = m + (i % cols) * (bw + 10), y - 46 - (i // cols) * 56
        c.setFillColor(HexColor("#f3f5f7"))
        c.roundRect(bx, by, bw, 48, 6, stroke=0, fill=1)
        c.setFillColor(GREY)
        c.setFont("Helvetica", 8.5)
        c.drawString(bx + 9, by + 32, k)
        big, _, small = v.partition(", ")
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(bx + 9, by + 14, big)
        if small:
            c.setFont("Helvetica", 8)
            c.drawString(bx + 9, by + 5, "at " + small)
    y -= 56 * ((len(f) + cols - 1) // cols) + 22

    def chart(title, data, height):
        nonlocal y
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(m, y, title)
        _bars(c, m + 26, y - height - 16, w - 2 * m - 26, height, data)
        y -= height + 54

    chart("Electricity used per " + ("hour" if r["kind"] == "daily" else "day") + ", kWh", r["bars"], 170)
    if r["kind"] != "daily" and any(v is not None for _, v in r["profile"]):
        chart("Average for each hour of the day, kWh", r["profile"], 120)

    def text(s, bold=False, colour=INK):
        nonlocal y
        for part in simpleSplit(s, "Helvetica", 10, w - 2 * m):
            if y < 70:
                foot()
                c.showPage()
                y = h - 60
            c.setFillColor(colour)
            c.setFont("Helvetica-Bold" if bold else "Helvetica", 12 if bold else 10)
            c.drawString(m, y, part)
            y -= 18 if bold else 15

    def foot():
        c.setFillColor(GREY)
        c.setFont("Helvetica", 8.5)
        c.drawString(m, 32, f"Made {r['made']}. The meter moves in 0.1 kWh steps, so hours are averages.")
        c.drawRightString(w - m, 32, "Made with love by ADGSTUDIOS")

    text("Top-ups", True)
    for t, k in r["topups"] or [("", 0)]:
        text(f"{t}: {k:.1f} kWh" if t else "None.", colour=INK if t else GREY)
    y -= 8
    text("Alerts", True)
    shown = r["alerts"][:25]
    for t, a in shown or [("", "")]:
        text(f"{t}: {a}" if t else "None.", colour=INK if t else GREY)
    if len(r["alerts"]) > len(shown):
        text(f"and {len(r['alerts']) - len(shown)} more on the dashboard.", colour=GREY)
    y -= 8
    if r["photos"]["n"]:
        text(f"The camera delivered {r['photos']['ok']} of {r['photos']['n']} photos.", colour=GREY)
    foot()
    c.save()
    return buf.getvalue()
