import time

import pytest
from fastapi.testclient import TestClient

from server.app import create_app, hash_password
from server.demo import fake_photo, write_calibration

H = {"X-EnergyVision": "1"}
LOGIN = {"username": "tester", "password": "test-only-password"}


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path, {"ADMIN_USER": "tester", "ADMIN_HASH": hash_password(LOGIN["password"]), "INSECURE_COOKIE": "1", "CAMERA_URL": "http://camera.invalid"}, run_loop=False)


@pytest.fixture
def client(app):
    return TestClient(app, follow_redirects=False)


def test_everything_needs_a_login(client):
    assert client.get("/").headers["location"] == "/login"
    for p in ["summary", "events", "readings", "camera", "settings", "photo", "live", "export.csv", "photo/20260101-000000.jpg"]:
        assert client.get("/api/" + p).status_code == 401, p
    for p in ["settings", "photo", "test-alert", "events/seen"]:
        assert client.post("/api/" + p, headers=H).status_code == 401, p


def test_login_logout_and_forged_requests(client):
    assert client.post("/api/login", json=LOGIN).status_code == 403
    assert client.post("/api/login", json={**LOGIN, "password": "no"}, headers=H).status_code == 401
    r = client.post("/api/login", json=LOGIN, headers=H)
    assert r.status_code == 200 and "HttpOnly" in r.headers["set-cookie"]
    assert client.get("/api/summary").status_code == 200
    old = client.cookies["ev_session"]
    client.post("/api/logout", headers=H)
    client.cookies.set("ev_session", old)
    assert client.get("/api/summary").status_code == 401


def test_password_guessing_is_blocked(client):
    for _ in range(5):
        client.post("/api/login", json={**LOGIN, "password": "no"}, headers=H)
    assert client.post("/api/login", json=LOGIN, headers=H).status_code == 429


def test_settings_are_checked(client):
    client.post("/api/login", json=LOGIN, headers=H)
    for bad in [{"warn_kwh": 90}, {"nope": 1}, {"tariff": "x"}, {"poll_s": 0}, [1], {"tariff": True}]:
        assert client.post("/api/settings", json=bad, headers=H).status_code == 400, bad
    assert client.post("/api/settings", json={"tariff": 3.5}, headers=H).json()["tariff"] == 3.5


def test_photo_to_dashboard(app, client, monkeypatch):
    svc = app.state.svc
    write_calibration(svc.data / "calibration")
    st = {"battery": {"temperature_c": 36.0, "percent": 90, "charging": True}, "wifi": {"rssi": -60}, "memory_kb": 9000}
    shown = {"text": "162.5"}
    monkeypatch.setattr(svc, "photograph", lambda: (fake_photo(shown["text"]), st, 0.5))
    for _ in range(3):
        svc.tick()
    client.post("/api/login", json=LOGIN, headers=H)
    s = client.get("/api/summary").json()
    assert s["balance"] == 162.5 and s["level"] == "warning"
    e = client.get("/api/events").json()
    assert e[0]["title"] == "Must top up: 162.5 kWh left"
    name = client.get("/api/readings").json()[0]["crop"]
    assert client.get("/api/photo/" + name).content[:2] == b"\xff\xd8"
    assert client.get("/api/photo/..%2Fenergy.db").status_code == 404
    st["battery"]["charging"] = False
    shown["text"] = "162.4"
    svc.tick()
    assert client.get("/api/events").json()[0]["kind"] == "power"


def test_offline_alert(app):
    svc = app.state.svc
    svc.started = time.time() - 3600
    svc.tick()  # camera.invalid does not resolve
    assert svc.db.one("SELECT kind FROM events")["kind"] == "offline"
    svc.tick()
    assert svc.db.one("SELECT count(*) n FROM events")["n"] == 1
    svc.housekeeping()


def test_email_goes_once_to_each_person(app, monkeypatch):
    svc, sent, fail = app.state.svc, [], ["b@example.com"]
    svc.env.update(SMTP_HOST="mail.invalid", ALERT_EMAIL="a@example.com, b@example.com")

    def send(host, to, e, photo):
        if to in fail:
            raise OSError
        sent.append((to, e["title"]))
    monkeypatch.setattr(svc, "send", send)
    svc.db.event("low", "warning", "Must top up", "x")
    svc.db.event("away", "info", "quiet", "x")
    svc.email()
    fail.clear()
    svc.email()
    svc.email()
    assert sent == [("a@example.com", "Must top up"), ("b@example.com", "Must top up")]
