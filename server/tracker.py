"""Turns raw readings into a trusted balance history, and raises alerts."""
import time

CONFIRM = 3           # photos in a row that must agree before a surprising change is believed
WEAK = 0.2            # below min_confidence but above this, a reading still counts if CONFIRM photos agree
AWAY_MIN = 45         # then remind someone to put the camera back
LEVELS = ("ok", "warning", "emergency", "critical")
SURGE_GAP_H = 1       # do not repeat a high-use alert sooner than this
REPEAT_H = {"warning": 24, "emergency": 6, "critical": 1}


class Tracker:
    def __init__(self, db):
        self.db = db

    def last(self):
        return self.db.one("SELECT * FROM readings WHERE status='accepted' ORDER BY ts DESC, id DESC LIMIT 1")

    def _save(self, ts, kwh, conf, status, kind="", delta=0.0, crop=None, note=""):
        return self.db.run("INSERT INTO readings(ts,kwh,confidence,status,kind,delta,crop,note) VALUES(?,?,?,?,?,?,?,?)",
                           ts, kwh, conf, status, kind, round(delta, 3), crop, note)

    def reject(self, note, ts=None):
        self._save(ts or time.time(), None, None, "rejected", note=note)

    def _agreed(self, kwh, conf, ts, prev, s):
        """One hard digit can keep every photo below min_confidence. Believe the same number in CONFIRM photos in a row,
        but only for normal use: a rise or a sudden fall still needs clear photos."""
        if conf < WEAK or not prev:
            return False
        fall = prev["kwh"] - kwh
        if not -0.05 < fall <= s["max_kw"] * max(ts - prev["ts"], 0) / 3600 + 0.15:
            return False
        run = self.db.all("SELECT kwh,confidence FROM readings ORDER BY ts DESC, id DESC LIMIT ?", CONFIRM - 1)
        return len(run) == CONFIRM - 1 and all(
            r["kwh"] is not None and abs(r["kwh"] - kwh) < 0.05 and r["confidence"] >= WEAK for r in run)

    def add(self, kwh, conf, crop=None, ts=None):
        """Returns the kind of change accepted, or 'waiting' / 'rejected'."""
        ts, s = ts or time.time(), self.db.settings()
        prev = self.last()
        if conf < s["min_confidence"] and not self._agreed(kwh, conf, ts, prev, s):
            self._save(ts, kwh, conf, "rejected", crop=crop, note="not sure enough")
            return "rejected"
        if prev:
            delta = kwh - prev["kwh"]
            hours = max(ts - prev["ts"], 0) / 3600
            if abs(delta) < 0.05:
                self._save(ts, kwh, conf, "accepted", "same")
                self._levels(kwh, ts, s)
                return "same"
            if delta < 0 and -delta <= s["max_kw"] * hours + 0.15:
                self._save(ts, kwh, conf, "accepted", "use", delta, crop)
                self._levels(kwh, ts, s)
                return "use"
        # First reading, a rise, or a fall too fast to be normal: wait for agreement.
        run = self.db.all("SELECT * FROM readings ORDER BY ts DESC, id DESC LIMIT ?", CONFIRM - 1)
        agree = len(run) == CONFIRM - 1 and all(r["status"] == "waiting" and -0.05 <= r["kwh"] - kwh <= 0.5 for r in run)
        if not agree:
            self._save(ts, kwh, conf, "waiting", crop=crop, note="waiting for confirmation")
            return "waiting"
        if not prev:
            self._save(ts, kwh, conf, "accepted", "first", 0, crop)
            self._levels(kwh, ts, s)
            return "first"
        kind = "topup" if delta >= 1 else "fix" if delta > 0 else "drop"
        self._save(ts, kwh, conf, "accepted", kind, delta, crop)
        if kind != "fix":
            old = self.db.one("SELECT crop FROM readings WHERE status='accepted' AND crop IS NOT NULL AND ts<=? ORDER BY ts DESC LIMIT 1", prev["ts"])
            title, sev = (f"Top-up of {delta:.1f} kWh", "good") if kind == "topup" else (f"Balance fell by {-delta:.1f} kWh at once", "warning")
            body = f"The meter went from {prev['kwh']:.1f} to {kwh:.1f} kWh. Seen in {CONFIRM} photos in a row."
            if kind == "drop":
                body += " That is faster than normal use. The cause is not known; check the meter."
            self.db.event(kind, sev, title, body, prev["kwh"], kwh, old and old["crop"], crop, ts)
        self._levels(kwh, ts, s)
        return kind

    def level(self, kwh, s=None):
        s = s or self.db.settings()
        return ("critical" if kwh < s["critical_kwh"] else "emergency" if kwh < s["emergency_kwh"]
                else "warning" if kwh < s["warn_kwh"] else "ok")

    def _levels(self, kwh, ts, s):
        level, state = self.level(kwh, s), self.db.get("level", {"level": "ok", "ts": 0})
        worse = LEVELS.index(level) > LEVELS.index(state["level"])
        due = level != "ok" and ts - state["ts"] >= REPEAT_H[level] * 3600
        if worse or due:
            title = {"warning": f"Must top up: {kwh:.1f} kWh left", "emergency": f"EMERGENCY: only {kwh:.1f} kWh left",
                     "critical": f"CRITICAL: {kwh:.1f} kWh left"}[level]
            limit = s[{"warning": "warn_kwh", "emergency": "emergency_kwh", "critical": "critical_kwh"}[level]]
            body = f"You are below {limit:g} kWh. " + {"warning": "Buy electricity soon.", "emergency": "Buy electricity today.",
                                                       "critical": "Buy electricity now, before the power goes off."}[level]
            self.db.event("low", level, title, body, after=kwh, ts=ts)
            self.db.put("level", {"level": level, "ts": ts})
        elif level != state["level"]:  # topped up
            self.db.put("level", {"level": level, "ts": ts})

    def sight(self, visible, ts=None, why=""):
        """People take the camera off the meter to load electricity. Log that quietly; only nag if it stays away."""
        ts, a = ts or time.time(), self.db.get("away")
        if visible:
            if a and a["logged"]:
                mins = max(1, round((ts - a["since"]) / 60))
                self.db.event("back", "good", "Camera sees the meter again", f"It could not see the meter for {mins} min. If electricity was loaded, the top-up is logged once three photos agree.", ts=ts)
            if a:
                self.db.put("away", None)
            return
        a = a or {"since": ts, "n": 0, "logged": False, "nagged": False}
        a["n"] += 1
        if not a["logged"] and a["n"] >= CONFIRM:
            a["logged"] = True
            self.db.event("away", "info", "Camera cannot see the meter", f"It was moved or is blocked ({why}). Readings are paused.", ts=ts)
        if not a["nagged"] and ts - a["since"] >= AWAY_MIN * 60:
            a["nagged"] = True
            self.db.event("away", "warning", "Put the camera back", f"The meter has not been visible for {AWAY_MIN} minutes, so usage and low-balance alerts are paused.", ts=ts)
        self.db.put("away", a)

    def condition(self, name, active, severity, title, body, ts=None):
        """One alert when a problem starts and one when it ends."""
        ts, key = ts or time.time(), "cond_" + name
        was = self.db.get(key, False)
        if active and not was:
            if name == "surge" and ts - self.db.get("surge_ts", 0) < SURGE_GAP_H * 3600:
                return
            if name == "surge":
                self.db.put("surge_ts", ts)
            self.db.event(name, severity, title, body, ts=ts)
        elif was and not active:
            self.db.event(name, "good", {"offline": "Camera is back", "hot": "Phone has cooled down",
                                         "power": "Phone is charging again", "surge": "Use is back to normal"}[name], "", ts=ts)
        if bool(active) != was:
            self.db.put(key, bool(active))
