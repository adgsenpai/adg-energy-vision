"""Dashboard, API and the loop that photographs the meter."""
import asyncio
import base64
import csv
import hashlib
import hmac
import html
import io
import logging
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from . import report, stats
from .db import DB
from .live import Live
from .tracker import Tracker
from .vision import MeterReader, ReadError

log = logging.getLogger("energy")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
WEB = Path(__file__).parent / "web"
COOKIE, SESSION_DAYS = "ev_session", 90


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)
    return base64.urlsafe_b64encode(salt).decode() + "." + base64.urlsafe_b64encode(key).decode()


def check_password(password, stored):
    try:
        salt = base64.urlsafe_b64decode(stored.split(".")[0])
    except (ValueError, IndexError):
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


def email_html(e, when, url, rows=()):
    """Tables with padding on every cell: email apps often drop margins and inline-block, which makes lines overlap."""
    colour = {"good": "#0a7d1b", "warning": "#9a6700", "emergency": "#b8501c", "critical": "#c02627", "report": "#1757ac"}.get(e["severity"], "#444444")
    font = "font-family:Arial,Helvetica,sans-serif;"
    title, body, url = html.escape(e["title"]), html.escape(e["body"]), html.escape(url, quote=True)
    button = f"""<tr><td style="padding:0 24px 24px"><table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
<td bgcolor="#ffc83d" style="padding:14px 24px;border-radius:8px;{font}font-size:16px;line-height:20px"><a href="{url}" style="color:#1b1500;text-decoration:none;font-weight:bold">Open the dashboard</a></td></tr></table></td></tr>""" if url else ""
    facts = "".join(f"""<tr><td style="padding:0 24px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
<td style="padding:10px 0;border-top:1px solid #eeeeee;{font}font-size:15px;line-height:20px;color:#555555">{html.escape(k)}</td>
<td align="right" style="padding:10px 0;border-top:1px solid #eeeeee;{font}font-size:15px;line-height:20px;font-weight:bold;color:#191919">{html.escape(v)}</td></tr></table></td></tr>""" for k, v in rows)
    if facts:
        facts += '<tr><td height="20" style="font-size:0;line-height:20px">&nbsp;</td></tr>'
    return f"""<!doctype html><html lang="en"><body style="margin:0;padding:0">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td align="center" style="padding:16px 8px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff" style="max-width:520px;border:1px solid #dddddd;border-radius:12px;text-align:left">
<tr><td bgcolor="{colour}" height="6" style="font-size:0;line-height:6px;border-radius:12px 12px 0 0">&nbsp;</td></tr>
<tr><td style="padding:24px 24px 8px;{font}font-size:24px;line-height:32px;font-weight:bold;color:{colour}">{title}</td></tr>
<tr><td style="padding:0 24px 8px;{font}font-size:16px;line-height:24px;color:#191919">{body}</td></tr>
<tr><td style="padding:0 24px 24px;{font}font-size:14px;line-height:20px;color:#666666">{when}</td></tr>
{facts}{button}
<tr><td style="padding:16px 24px;border-top:1px solid #eeeeee;{font}font-size:13px;line-height:20px;color:#767676">Made with love by ADGSTUDIOS</td></tr>
</table></td></tr></table></body></html>"""


class Service:
    def __init__(self, data: Path, env):
        self.data, self.env = data, env
        self.photos = data / "photos"
        self.photos.mkdir(parents=True, exist_ok=True)
        self.db = DB(data / "energy.db")
        self.tracker = Tracker(self.db)
        self.tz = env.get("TIMEZONE", "Africa/Johannesburg")
        self.url, self.token = env.get("CAMERA_URL", ""), env.get("CAMERA_TOKEN", "")
        self.demo = env.get("DEMO") == "1"
        self.reader, self.status, self.cache = None, {}, (0, None)
        self.lock, self.stop, self.wake = threading.Lock(), threading.Event(), threading.Event()
        self.unsure = 0  # refused readings in a row
        self.last_error = ""
        self.started = time.time()

    def headers(self):
        return {"Authorization": "Bearer " + self.token, "X-EnergyVision": "1"}

    def photograph(self):
        """One photo at a time; the meter may be on slow Wi-Fi."""
        with self.lock:
            t = time.time()
            with httpx.Client(headers=self.headers(), timeout=httpx.Timeout(45, connect=10)) as c:
                r = c.get(self.url + "/snapshot")
                r.raise_for_status()
                took = time.time() - t
                try:
                    st = c.get(self.url + "/status").json()
                except (httpx.HTTPError, ValueError):
                    st = {}
            tmp = self.data / "latest.tmp"
            tmp.write_bytes(r.content)
            tmp.replace(self.data / "latest.jpg")
            return r.content, st, took

    def tick(self):
        now, s = time.time(), self.db.settings()
        try:
            photo, st, took = self.photograph()
        except (httpx.HTTPError, OSError) as e:
            err = type(e).__name__
            self.last_error = err
            self.db.run("INSERT OR REPLACE INTO camera(ts,ok,error) VALUES(?,0,?)", now, err)
            ok = self.db.one("SELECT max(ts) t FROM camera WHERE ok=1")["t"] or self.started
            mins = (now - ok) / 60
            if mins >= s["offline_min"]:
                self.tracker.condition("offline", True, "warning", "Camera offline", f"No photo for {mins:.0f} minutes. Check the phone, its charger and the Wi-Fi. It could also be a power cut.")
            return
        self.status, self.last_error = st, ""
        b, w = st.get("battery", {}), st.get("wifi", {})
        self.db.run("INSERT OR REPLACE INTO camera VALUES(?,1,?,?,?,?,?,?,'')", now, round(took, 2), b.get("temperature_c"), b.get("percent"),
                    int(bool(b.get("charging"))), w.get("rssi"), st.get("memory_kb"))
        self.tracker.condition("offline", False, "", "", "")
        if b:
            hot = b["temperature_c"] >= (s["hot_c"] - 3 if self.db.get("cond_hot") else s["hot_c"])
            self.tracker.condition("hot", hot, "warning", f"Camera phone is hot: {b['temperature_c']:.0f} °C", "Move it out of the sun or give it some air.")
            self.tracker.condition("power", not b.get("charging"), "warning", "Camera phone is not charging", f"Battery {b.get('percent')}%. This can mean a power cut, a tripped plug or a loose cable.")
        try:
            if not self.reader:
                self.reader = MeterReader(self.data / "calibration/reference.jpg", self.data / "calibration/calibration.json")
            r = self.reader.read(photo)
            self.tracker.sight(True, now)
            name = time.strftime("%Y%m%d-%H%M%S", time.gmtime(now)) + ".jpg"
            prev = self.tracker.last()
            changed = not prev or abs(prev["kwh"] - r["kwh"]) >= 0.05
            if changed:
                (self.photos / name).write_bytes(r["crop"])
            (self.data / "clean.jpg").write_bytes(r["clean"])
            kind = self.tracker.add(r["kwh"], r["confidence"], name if changed else None, now)
            log.info("read %s kWh, confidence %.2f, %s", r["text"], r["confidence"], kind)
            self.unsure = self.unsure + 1 if kind == "rejected" else 0
        except (ReadError, OSError) as e:
            log.warning("not read: %s", e)
            self.last_error = str(e)
            self.tracker.reject(str(e)[:200], now)
            self.tracker.sight(False, now, str(e)[:120])
        self.watch(now)

    def watch(self, now):
        """High-use alert, only while readings are fresh."""
        s = stats.compute(self.db, self.tz, now)
        self.cache = (time.time(), s)
        x = s.get("surge")
        if x and now - s["read_at"] < 600:
            self.tracker.condition("surge", x["active"], "warning", f"Using a lot of electricity: {x['kw']:.1f} kW",
                                   f"This time of day is usually about {x['normal']:.1f} kW. Check the geyser, oven, heaters and aircon.", now)

    def email(self):
        """Sends new alerts by email if SMTP_HOST is set, one message per person. Failed ones are tried again next time."""
        host, people = self.env.get("SMTP_HOST"), [x.strip() for x in self.env.get("ALERT_EMAIL", "").split(",") if x.strip()]
        if not host or not people:
            return
        for e in self.db.all("SELECT * FROM events WHERE emailed=0 AND severity!='info' AND ts>? ORDER BY id LIMIT 5", time.time() - 86400):
            photo = self.photos / (e["photo_after"] or "none")
            if not self.deliver(host, people, f"mail_{e['id']}", e, [(photo.read_bytes(), "image", "jpeg", "meter.jpg")] if photo.is_file() else []):
                return
            self.db.run("UPDATE events SET emailed=1 WHERE id=?", e["id"])
            self.db.run("DELETE FROM kv WHERE k=?", f"mail_{e['id']}")
            log.info("emailed alert %s to %d people", e["id"], len(people))
        self.reports(host, people)

    def deliver(self, host, people, key, e, files):
        """Once to each person, also when a later one fails and it is tried again. Returns True when everybody has it."""
        done = self.db.get(key, [])
        try:
            for to in people:
                if to not in done:
                    self.send(host, to, e, files)
                    done.append(to)
                    self.db.put(key, done)
        except (OSError, smtplib.SMTPException) as x:
            log.warning("email failed: %s", type(x).__name__)
            return False
        return True

    def reports(self, host, people, now=None):
        """Emails the last full day, week and month once each, at the chosen hour. A report more than 3 days late is skipped."""
        now, s, tz = now or time.time(), self.db.settings(), ZoneInfo(self.tz)
        for kind in report.KINDS:
            start, end = report.period(kind, now, tz)
            due, mark = end.replace(hour=int(s["report_hour"])).timestamp(), f"{start:%Y-%m-%d}"
            if not s[kind + "_report"] or not due <= now < due + 3 * 86400 or self.db.get(f"report_{kind}") == mark:
                continue
            r = report.collect(self.db, self.tz, kind, 1, now)
            if r:
                e = {"severity": "report", "title": f"{kind.capitalize()} electricity report: {r['used']:.1f} kWh used", "ts": now, "rows": report.facts(r),
                     "body": f"{r['title']}. {r['partial']} The charts are in the attached PDF."}
                if not self.deliver(host, people, f"mail_{kind}_{mark}", e, [(report.pdf(r), "application", "pdf", f"electricity-{kind}-{mark}.pdf")]):
                    continue
                log.info("emailed %s report for %s to %d people", kind, mark, len(people))
            self.db.put(f"report_{kind}", mark)
            self.db.run("DELETE FROM kv WHERE k=?", f"mail_{kind}_{mark}")

    def send(self, host, to, e, files):
        m = EmailMessage()
        m["Subject"], m["To"], m["From"] = e["title"], to, f"ADG Energy Vision <{self.env.get('SMTP_FROM', '')}>"
        m["Date"], m["Message-ID"] = formatdate(localtime=False), make_msgid(domain=self.env.get("SMTP_FROM", "x@localhost").split("@")[-1])
        url, when = self.env.get("PUBLIC_URL", ""), datetime.fromtimestamp(e["ts"], ZoneInfo(self.tz)).strftime("%a %d %b %Y, %H:%M")
        rows = e.get("rows", [])
        m.set_content(f"{e['title']}\n\n{e['body']}\n\n{''.join(f'{k}: {v}' + chr(10) for k, v in rows)}\n{when}\n{url}\n\nMade with love by ADGSTUDIOS\n")
        m.add_alternative(email_html(e, when, url, rows), subtype="html")
        for data, kind, sub, name in files:
            m.add_attachment(data, maintype=kind, subtype=sub, filename=name)
        with smtplib.SMTP(host, int(self.env.get("SMTP_PORT", "587")), timeout=20) as c:
            if self.env.get("SMTP_TLS") != "0":
                c.starttls(context=ssl.create_default_context())
            if self.env.get("SMTP_USER"):
                c.login(self.env["SMTP_USER"], self.env.get("SMTP_PASSWORD", ""))
            c.send_message(m)

    def housekeeping(self):
        now = time.time()
        keep = {r[k] for r in self.db.all("SELECT photo_before,photo_after FROM events") for k in ("photo_before", "photo_after")}
        for f in self.photos.glob("*.jpg"):
            if f.stat().st_mtime < now - 30 * 86400 and f.name not in keep:
                f.unlink()
        self.db.run("DELETE FROM camera WHERE ts<?", now - 90 * 86400)
        self.db.run("DELETE FROM sessions WHERE expires<?", now)
        folder = self.data / "backups"
        folder.mkdir(exist_ok=True)
        src, dst = sqlite3.connect(self.db.path), sqlite3.connect(folder / time.strftime("energy-%Y%m%d.db"))
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        for old in sorted(folder.glob("energy-*.db"))[:-14]:
            old.unlink()

    def pause(self, took):
        """Seconds until the next photo. An unsure reading gets up to 3 quick new photos."""
        return 5 if 1 <= self.unsure <= 3 else max(5, self.db.settings()["poll_s"] - took)

    def loop(self):
        cleaned = 0
        while not self.stop.is_set():
            t = time.time()
            for job in [self.tick, self.email] + ([self.housekeeping] if t - cleaned > 86400 else []):
                try:
                    job()
                    if job == self.housekeeping:
                        cleaned = t
                except Exception:
                    log.exception("%s failed", job.__name__)
            self.wake.wait(self.pause(time.time() - t))
            self.wake.clear()

    def summary(self):
        at, val = self.cache
        if time.time() - at > 10:
            val = stats.compute(self.db, self.tz)
            self.cache = (time.time(), val)
        cam = self.db.one("SELECT * FROM camera ORDER BY ts DESC LIMIT 1")
        day = self.db.one("SELECT count(*) n, sum(ok) ok FROM camera WHERE ts>?", time.time() - 86400)
        read = self.db.one("SELECT count(*) n, sum(status='accepted') ok FROM readings WHERE ts>?", time.time() - 86400)
        return {**val, "now": time.time(), "demo": self.demo, "timezone": self.tz,
                "level": self.tracker.level(val["balance"]) if val["balance"] is not None else "unknown",
                "problem": self.last_error, "away": self.db.get("away"), "camera": cam, "camera_day": day, "reads_day": read,
                "unseen": self.db.one("SELECT count(*) n FROM events WHERE seen=0")["n"],
                "email_on": bool(self.env.get("SMTP_HOST") and self.env.get("ALERT_EMAIL"))}


class Limiter:
    """Failed logins per address and overall."""

    def __init__(self):
        self.fails, self.lock = {}, threading.Lock()

    def blocked(self, ip):
        with self.lock:
            cut = time.time() - 900
            self.fails = {k: [t for t in v if t > cut] for k, v in self.fails.items() if v[-1] > cut}
            return len(self.fails.get(ip, [])) >= 5 or sum(map(len, self.fails.values())) >= 50

    def fail(self, ip):
        with self.lock:
            self.fails.setdefault(ip, []).append(time.time())


def create_app(data=None, env=None, run_loop=True):
    env = dict(os.environ if env is None else env)
    svc = Service(Path(data or env.get("DATA_DIR", "data")), env)
    video = Live(svc.url, svc.headers())
    limiter, secure = Limiter(), env.get("INSECURE_COOKIE") != "1"

    @asynccontextmanager
    async def life(_):
        th = None
        if run_loop and svc.url and not svc.demo:
            th = threading.Thread(target=svc.loop, name="meter", daemon=True)
            th.start()
        yield
        svc.stop.set()
        svc.wake.set()
        await video.close()
        if th:
            await asyncio.to_thread(th.join, 5)

    app = FastAPI(title="ADG Energy Vision", lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.svc = svc
    if svc.demo and not svc.tracker.last():
        from .demo import fake_photo, seed, write_calibration
        photo = fake_photo(f"{seed(svc.db):.1f}")
        write_calibration(svc.data / "calibration")
        (svc.data / "latest.jpg").write_bytes(photo)
        (svc.data / "clean.jpg").write_bytes(MeterReader(svc.data / "calibration/reference.jpg", svc.data / "calibration/calibration.json").read(photo)["clean"])

    @app.middleware("http")
    async def headers(request: Request, call_next):
        if request.method not in ("GET", "HEAD") and request.headers.get("x-energyvision") != "1":
            return JSONResponse({"detail": "missing header"}, 403)  # browsers cannot add it cross-site
        r = await call_next(request)
        r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                          "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                          "X-Robots-Tag": "noindex, nofollow"})
        r.headers.setdefault("Cache-Control", "no-store")
        return r

    def signed_in(request: Request):
        if svc.demo:
            return True
        t = request.cookies.get(COOKIE, "")
        return bool(t) and svc.db.one("SELECT 1 FROM sessions WHERE hash=? AND expires>?", hashlib.sha256(t.encode()).hexdigest(), time.time()) is not None

    def user(request: Request):
        if not signed_in(request):
            raise HTTPException(401, "sign in first")

    def writer(request: Request):
        user(request)
        if svc.demo:
            raise HTTPException(403, "demo is read-only")

    @app.get("/health")
    def health():
        svc.db.one("SELECT 1")
        return {"ok": True}

    @app.get("/")
    def index(request: Request):
        return FileResponse(WEB / "index.html") if signed_in(request) else RedirectResponse("/login", 303)

    @app.get("/login")
    def login_page(request: Request):
        return RedirectResponse("/", 303) if signed_in(request) else FileResponse(WEB / "login.html")

    @app.api_route("/download/energy-vision.apk", methods=["GET", "HEAD"])
    def apk():
        f = svc.data / "energy-vision.apk"
        if not f.is_file():
            raise HTTPException(404, "no app here")
        return FileResponse(f, media_type="application/vnd.android.package-archive", filename="energy-vision.apk")

    @app.get("/static/{name}")
    def static(name: str):
        f = WEB / "static" / name
        if not re.fullmatch(r"[a-z0-9.-]+", name) or not f.is_file():
            raise HTTPException(404)
        return FileResponse(f, headers={"Cache-Control": "public, max-age=300"})

    @app.post("/api/login")
    async def login(request: Request):
        ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")
        if limiter.blocked(ip):
            raise HTTPException(429, "Too many tries. Wait 15 minutes.")
        try:
            body = await request.json()
            name, pw = str(body["username"])[:100], str(body["password"])[:200]
        except (ValueError, KeyError, TypeError):
            raise HTTPException(400, "bad request") from None
        good = await asyncio.to_thread(check_password, pw, env.get("ADMIN_HASH", ""))
        if not (good and hmac.compare_digest(name.encode(), env.get("ADMIN_USER", "").encode())):
            limiter.fail(ip)
            raise HTTPException(401, "Wrong username or password.")
        t, now = secrets.token_urlsafe(32), time.time()
        svc.db.run("INSERT INTO sessions VALUES(?,?,?,?)", hashlib.sha256(t.encode()).hexdigest(), now, now + SESSION_DAYS * 86400,
                   request.headers.get("user-agent", "")[:200])
        r = JSONResponse({"ok": True})
        r.set_cookie(COOKIE, t, max_age=SESSION_DAYS * 86400, httponly=True, secure=secure, samesite="lax")
        return r

    @app.post("/api/logout")
    def logout(request: Request):
        svc.db.run("DELETE FROM sessions WHERE hash=?", hashlib.sha256(request.cookies.get(COOKIE, "").encode()).hexdigest())
        r = JSONResponse({"ok": True})
        r.delete_cookie(COOKIE)
        return r

    @app.get("/api/summary", dependencies=[Depends(user)])
    def summary():
        return svc.summary()

    @app.get("/api/events", dependencies=[Depends(user)])
    def events(after: int = 0, limit: int = 100):
        return svc.db.all("SELECT * FROM events WHERE id>? ORDER BY id DESC LIMIT ?", after, max(1, min(limit, 500)))

    @app.post("/api/events/seen", dependencies=[Depends(writer)])
    def seen():
        svc.db.run("UPDATE events SET seen=1 WHERE seen=0")
        return {"ok": True}

    @app.get("/api/readings", dependencies=[Depends(user)])
    def readings(limit: int = 100):
        return svc.db.all("SELECT * FROM readings WHERE kind!='same' ORDER BY id DESC LIMIT ?", max(1, min(limit, 1000)))

    @app.get("/api/camera", dependencies=[Depends(user)])
    def camera():
        rows = svc.db.all("SELECT * FROM camera WHERE ts>? ORDER BY ts", time.time() - 86400)
        return {"history": rows[:: max(1, len(rows) // 300)], "status": svc.status}

    @app.get("/api/settings", dependencies=[Depends(user)])
    def get_settings():
        return svc.db.settings()

    @app.post("/api/settings", dependencies=[Depends(writer)])
    async def set_settings(request: Request):
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("expected settings")
            out = svc.db.save_settings(body)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        svc.cache = (0, None)
        return out

    @app.post("/api/test-alert", dependencies=[Depends(writer)])
    def test_alert():
        svc.db.event("test", "warning", "Test alert", "If you can see this, alerts work.")
        return {"ok": True}

    @app.get("/api/photo", dependencies=[Depends(user)])
    def photo(crop: bool = False):
        f = svc.data / ("clean.jpg" if crop else "latest.jpg")
        if not f.is_file():
            raise HTTPException(404, "no photo yet")
        return FileResponse(f, media_type="image/jpeg")

    @app.post("/api/photo", dependencies=[Depends(writer)])
    def take_photo():
        try:
            photo = svc.photograph()[0]
            svc.wake.set()  # read the meter again now
            return Response(photo, media_type="image/jpeg")
        except (httpx.HTTPError, OSError):
            raise HTTPException(503, "The camera did not answer.") from None

    @app.get("/api/photo/{name}", dependencies=[Depends(user)])
    def evidence(name: str):
        f = svc.photos / name
        if not re.fullmatch(r"\d{8}-\d{6}\.jpg", name) or not f.is_file():
            raise HTTPException(404)
        return FileResponse(f, media_type="image/jpeg")

    @app.get("/api/live", dependencies=[Depends(writer)])
    async def live(after: int = -1):
        got = await video.next(after)
        if not got:
            raise HTTPException(503, "The camera did not answer.")
        return Response(got[1], media_type="image/jpeg", headers={"X-Frame": str(got[0])})

    @app.get("/api/report/{kind}.pdf", dependencies=[Depends(user)])
    def report_pdf(kind: str, back: int = 0):
        if kind not in report.KINDS or not 0 <= back <= 24:
            raise HTTPException(404)
        r = report.collect(svc.db, svc.tz, kind, back)
        if not r:
            raise HTTPException(404, "There are no readings for that time yet.")
        name = f"electricity-{kind}-{datetime.fromtimestamp(r['start'], r['tz']):%Y-%m-%d}.pdf"
        return Response(report.pdf(r, svc.demo), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/export.csv", dependencies=[Depends(user)])
    def export():
        f = io.StringIO()
        w = csv.writer(f)
        w.writerow(["time_utc", "balance_kwh", "change_kwh", "kind", "confidence"])
        for r in svc.db.all("SELECT * FROM readings WHERE status='accepted' AND kind!='same' ORDER BY ts,id"):
            w.writerow([time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(r["ts"])), r["kwh"], r["delta"], r["kind"], r["confidence"]])
        return Response(f.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=energy-vision.csv"})

    return app
