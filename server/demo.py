"""Fills a database with made-up data for screenshots, tests and the public demo."""
import json
import math
import random
import time

import cv2
import numpy as np

from .tracker import Tracker
from .vision import DIGITS

CELLS = [[300 + i * 151, 990, 400 + i * 151, 1240] for i in range(6)]
CALIBRATION = {"cells": CELLS, "decimals": 1, "dot": [1030, 1232]}


def fake_photo(text, blur=5.0, noise=3.0, scale=1.0, angle=0.0, shift=(0, 0), light=1.0, seed=1):
    """A made-up meter, as the phone would photograph it. text is like '162.5'."""
    img = np.full((1944, 2592, 3), 205, np.uint8)
    cv2.rectangle(img, (0, 60), (2060, 1944), (222, 222, 218), -1)
    cv2.rectangle(img, (2060, 0), (2592, 1944), (30, 30, 34), -1)
    cv2.putText(img, "DEMO METER", (560, 330), cv2.FONT_HERSHEY_DUPLEX, 4, (60, 60, 60), 12)
    cv2.putText(img, "kWh", (1500, 480), cv2.FONT_HERSHEY_DUPLEX, 2, (80, 80, 80), 6)
    cv2.rectangle(img, (120, 580), (1400, 1340), (120, 120, 120), 14)
    cv2.rectangle(img, (150, 610), (1370, 1310), (95, 104, 98), -1)
    for i, n in enumerate("123"):
        x = 160 + i * 520
        cv2.rectangle(img, (x, 1690), (x + 340, 1930), (90, 90, 90), 9)
        cv2.putText(img, n, (x + 120, 1870), cv2.FONT_HERSHEY_DUPLEX, 4, (70, 70, 70), 12)
    ink = (38, 34, 36)
    whole, frac = text.split(".")
    digits = (whole + frac).rjust(6)
    for (x0, y0, x1, y1), d in zip(CELLS, digits):
        w, m, t = x1 - x0, (y0 + y1) // 2, 11
        seg = {"a": (x0 + t, y0 + t, x1 - t, y0 + t), "g": (x0 + t, m, x1 - t, m), "d": (x0 + t, y1 - t, x1 - t, y1 - t),
               "f": (x0 + t, y0 + 2 * t, x0 + t, m - t), "b": (x1 - t, y0 + 2 * t, x1 - t, m - t),
               "e": (x0 + t, m + t, x0 + t, y1 - 2 * t), "c": (x1 - t, m + t, x1 - t, y1 - 2 * t)}
        for s in DIGITS.get(d, ""):
            a = seg[s]
            cv2.line(img, a[:2], a[2:], ink, w // 5)
    cv2.circle(img, tuple(CALIBRATION["dot"]), 15, ink, -1)
    M = cv2.getRotationMatrix2D((800, 1100), angle, scale)
    M[:, 2] += shift
    img = cv2.warpAffine(img, M, (2592, 1944), borderValue=(30, 30, 34))
    out = cv2.GaussianBlur(img, (0, 0), blur).astype(np.float32) * light
    out += np.random.default_rng(seed).normal(0, noise, out.shape)
    return cv2.imencode(".jpg", np.clip(out, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def write_calibration(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "reference.jpg").write_bytes(fake_photo("162.5"))
    (folder / "calibration.json").write_text(json.dumps(CALIBRATION))


def seed(db, days=30, seed_value=7, balance=260.0, end=None):
    rnd, end = random.Random(seed_value), end or time.time()
    tr, t = Tracker(db), end - days * 86400
    for i in range(3):
        tr.add(balance, 1.0, ts=t - 180 + i * 60)
    real = balance
    with db.open() as c:
        while t < end:
            h = (t / 3600 + 2) % 24
            kw = 0.25 + 1.5 * math.exp(-((h - 7) ** 2) / 3) + 2.1 * math.exp(-((h - 19) ** 2) / 5) + 0.35 * (9 < h < 17)
            kw *= rnd.uniform(0.6, 1.4) * (1.2 if int((t / 86400 + 3) % 7) >= 5 else 1)
            t += 600
            real -= kw / 6
            now = math.floor(real * 10 + 1e-6) / 10
            if real < 62 and t < end - 3 * 86400:
                real += 300
                c.execute("INSERT INTO readings(ts,kwh,confidence,status,kind,delta) VALUES(?,?,1,'accepted','topup',300)", (t, now + 300))
                c.execute("INSERT INTO events(ts,kind,severity,title,body,before,after) VALUES(?,'topup','good','Top-up of 300.0 kWh',?,?,?)",
                          (t, f"The meter went from {now:.1f} to {now + 300:.1f} kWh. Seen in 3 photos in a row.", now, now + 300))
                balance = now + 300
            elif now < balance - 0.05:
                c.execute("INSERT INTO readings(ts,kwh,confidence,status,kind,delta) VALUES(?,?,0.97,'accepted','use',?)", (t, now, round(now - balance, 1)))
                balance = now
        for i in range(288):
            c.execute("INSERT OR REPLACE INTO camera VALUES(?,1,?,?,?,1,?,9200,'')",
                      (end - i * 300, round(rnd.uniform(0.6, 1.4), 2), round(36 + 2 * math.sin(i / 40) + rnd.random() / 2, 1), 90, -52 - rnd.randint(0, 6)))
    db.put("level", {"level": "ok", "ts": 0})
    tr._levels(balance, end, db.settings())
    return balance
