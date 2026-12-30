import io
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from server import report
from server.app import create_app
from server.db import DB

TZ = ZoneInfo("Africa/Johannesburg")


def at(*a):
    return datetime(*a, tzinfo=TZ).timestamp()


def fill(db, start, hours, kwh=1.0):
    """0.1 kWh steps at a steady kwh per hour."""
    n, left = round(hours * kwh * 10), 900.0
    db.run("INSERT INTO readings(ts,kwh,status,kind) VALUES(?,?,'accepted','first')", start, left)
    with db.open() as c:
        c.executemany("INSERT INTO readings(ts,kwh,status,kind,delta) VALUES(?,?,'accepted','use',-0.1)", [(start + (i + 1) * 360 / kwh, left - (i + 1) / 10) for i in range(n)])


def test_periods():
    now = at(2027, 3, 1, 9)  # a Monday
    f = lambda k, b=1: tuple(f"{d:%m-%d}" for d in report.period(k, now, TZ, b))
    assert f("daily") == ("02-28", "03-01") and f("weekly") == ("02-22", "03-01") and f("monthly") == ("02-01", "03-01")
    assert f("monthly", 0) == ("03-01", "04-01") and f("monthly", 2) == ("01-01", "02-01")


def test_figures_and_pdf(tmp_path):
    db = DB(tmp_path / "e.db")
    fill(db, at(2027, 2, 1), 28 * 24)
    now = at(2027, 3, 1, 9)
    for kind, used, bars in (("daily", 24, 24), ("weekly", 168, 7), ("monthly", 672, 28)):
        r = report.collect(db, "Africa/Johannesburg", kind, 1, now)
        assert r["used"] == pytest.approx(used, abs=0.2) and r["per_hour"] == pytest.approx(1, abs=0.01) and len(r["bars"]) == bars and not r["partial"]
        assert sum(v for _, v in r["bars"]) == pytest.approx(r["used"])
        text = PdfReader(io.BytesIO(report.pdf(r))).pages[0].extract_text()
        assert r["title"] in text and f"{r['used']:.1f} kWh" in text
    assert report.collect(db, "Africa/Johannesburg", "monthly", 2, now) is None


def test_reports_go_out_once_and_only_when_due(tmp_path, monkeypatch):
    svc = create_app(tmp_path, {"SMTP_HOST": "mail.invalid"}, run_loop=False).state.svc
    fill(svc.db, at(2027, 2, 24, 12), 5 * 24)
    sent = []
    monkeypatch.setattr(svc, "send", lambda host, to, e, files: sent.append((to, files[0][3], files[0][0][:4])))
    people = ["a@example.com", "b@example.com"]
    svc.reports("h", people, at(2027, 3, 1, 6, 59))
    assert sent == []
    for minute in (0, 1):
        svc.reports("h", people, at(2027, 3, 1, 7, minute))
    assert [s for s in sent if s[0] == people[0]] == [(people[0], f"electricity-{k}.pdf", b"%PDF") for k in ("daily-2027-02-28", "weekly-2027-02-22", "monthly-2027-02-01")]
    assert len(sent) == 6
    svc.db.save_settings({"daily_report": 0})
    svc.reports("h", people, at(2027, 3, 2, 8))
    assert len(sent) == 6


def test_download_needs_login_and_readings(tmp_path):
    app = create_app(tmp_path, {"DEMO": "1"}, run_loop=False)
    c = TestClient(app)
    r = c.get("/api/report/monthly.pdf")
    assert r.content[:4] == b"%PDF" and "electricity-monthly-" in r.headers["content-disposition"]
    assert c.get("/api/report/yearly.pdf").status_code == 404 and c.get("/api/report/daily.pdf?back=99").status_code == 404
    c2 = TestClient(create_app(tmp_path / "x", {}, run_loop=False))
    assert c2.get("/api/report/daily.pdf").status_code == 401
