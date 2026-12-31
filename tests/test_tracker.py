import pytest

from server import stats
from server.db import DB
from server.tracker import Tracker

T = 1_760_000_400  # a full hour


@pytest.fixture
def tr(tmp_path):
    t = Tracker(DB(tmp_path / "t.db"))
    for i in range(3):
        t.add(250.0, 1, ts=T - 180 + 60 * i)
    return t


def kinds(tr):
    return [(e["kind"], e["severity"]) for e in tr.db.all("SELECT * FROM events ORDER BY id")]


def test_first_reading_needs_three_photos(tmp_path):
    t = Tracker(DB(tmp_path / "t.db"))
    assert [t.add(162.4, 1, ts=T + i) for i in range(3)] == ["waiting", "waiting", "first"]


def test_one_misread_is_ignored(tr):
    assert tr.add(950.0, 1, ts=T) == "waiting"
    assert tr.add(250.0, 1, ts=T + 60) == "same"
    assert tr.add(249.9, 1, ts=T + 120) == "use"
    assert kinds(tr) == []


def test_low_confidence_is_rejected(tr):
    assert tr.add(249.9, 0.3, ts=T) == "rejected"
    assert tr.last()["kwh"] == 250.0


def test_top_up_while_the_camera_was_off_the_meter(tr):
    for i in range(6):
        tr.reject("meter not found", T + i * 60)
        tr.sight(False, T + i * 60, "meter not found")
    tr.sight(True, T + 360)
    assert [tr.add(k, 1, ts=T + 360 + i * 60) for i, k in enumerate([549.8, 549.8, 549.7])] == ["waiting", "waiting", "topup"]
    assert kinds(tr) == [("away", "info"), ("back", "good"), ("topup", "good")]
    s = stats.compute(tr.db, "Africa/Johannesburg", T + 3600)
    assert s["topups"][0]["kwh"] == 299.7 and s["last24"] == 0


def test_short_block_is_not_logged_and_long_one_nags_once(tr):
    tr.sight(False, T)
    tr.sight(True, T + 60)
    assert kinds(tr) == []
    for i in range(120):
        tr.sight(False, T + i * 60)
    assert kinds(tr) == [("away", "info"), ("away", "warning")]


def test_sudden_fall_is_reported_without_blame(tr):
    assert [tr.add(210.0, 1, ts=T + i * 60) for i in range(3)][-1] == "drop"
    e = tr.db.one("SELECT * FROM events")
    assert e["kind"] == "drop" and "not known" in e["body"]


def test_levels_200_100_50_and_reminders(tr):
    ts, seen = T, []
    for k in range(2499, 400, -1):
        ts += 120
        tr.add(k / 10, 1, ts=ts)
    for e in tr.db.all("SELECT * FROM events WHERE kind='low' ORDER BY id"):
        if e["severity"] not in seen:
            seen.append(e["severity"])
            assert e["after"] == {"warning": 199.9, "emergency": 99.9, "critical": 49.9}[e["severity"]]
    assert seen == ["warning", "emergency", "critical"]
    n = len(kinds(tr))
    tr.add(tr.last()["kwh"], 1, ts=ts + 60)
    assert len(kinds(tr)) == n
    tr.add(tr.last()["kwh"], 1, ts=ts + 3700)
    assert len(kinds(tr)) == n + 1


def test_hourly_use_adds_up(tr):
    ts = T
    for i in range(1, 31):
        ts += 360
        tr.add(250 - i / 10, 1, ts=ts)
    s = stats.compute(tr.db, "Africa/Johannesburg", ts)
    assert sum(h["kwh"] for h in s["hours"]) == pytest.approx(3.0, abs=0.01)
    assert next(round(h["kwh"], 1) for h in s["hours"] if h["ts"] in (T + 3600, T + 7200)) == 1.0
    assert s["avg_kw"] == pytest.approx(1.0, abs=0.05) and s["power_kw"] == pytest.approx(1.0, abs=0.1)
    assert s["eta"]["empty"] == pytest.approx(ts + 247 * 3600, rel=0.001)


def test_weak_readings_count_when_three_photos_agree(tr):
    assert [tr.add(249.9, 0.3, ts=T + 30 * i) for i in range(4)] == ["rejected", "rejected", "use", "same"]
    assert tr.last()["kwh"] == 249.9


@pytest.mark.parametrize("kwh,conf", [(249.9, 0.1), (550.0, 0.4), (49.9, 0.4)])
def test_weak_readings_never_confirm_guesses_or_jumps(tr, kwh, conf):
    assert {tr.add(kwh, conf, ts=T + 30 * i) for i in range(6)} == {"rejected"}
    assert tr.last()["kwh"] == 250.0


def test_weak_readings_that_disagree_are_rejected(tr):
    assert {tr.add(k, 0.4, ts=T + 600 + 30 * i) for i, k in enumerate([249.3, 249.7, 249.3, 249.7, 249.3])} == {"rejected"}
