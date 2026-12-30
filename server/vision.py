"""Reads a seven-segment prepaid meter from a photo.

1. Match the photo to a reference photo of the same meter (SIFT + homography), so a moved camera still works.
2. Flatten the lighting on the digit row.
3. Read every digit cell twice: against drawn templates, and by checking each segment. Both must agree.
"""
import json
from pathlib import Path

import cv2
import numpy as np

DIGITS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc",
          "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg"}
CW, CH, PAD = 50, 125, 14  # one cell after scaling, plus a margin


class ReadError(Exception):
    """The photo cannot be trusted; the message says why."""


def _segments(stroke=11):
    s, w, h, m = stroke, CW, CH, CH // 2
    boxes = {"a": (s, 0, w - s, s), "g": (s, m - s // 2, w - s, m + s // 2 + 1), "d": (s, h - s, w - s, h),
             "f": (0, s, s, m - s // 2), "b": (w - s, s, w, m - s // 2),
             "e": (0, m + s // 2, s, h - s), "c": (w - s, m + s // 2, w, h - s)}
    return {k: (x0 + PAD, y0 + PAD, x1 + PAD, y1 + PAD) for k, (x0, y0, x1, y1) in boxes.items()}


SEG = _segments()


def draw_digit(d, blur=4.0):
    img = np.zeros((CH + 2 * PAD, CW + 2 * PAD), np.float32)
    for s in DIGITS[d]:
        x0, y0, x1, y1 = SEG[s]
        img[y0:y1, x0:x1] = 1
    return cv2.GaussianBlur(img, (0, 0), blur)


TEMPLATES = {d: draw_digit(d) for d in DIGITS}


def _best_shift(cell, tpl):
    """Best correlation while sliding the template a few pixels."""
    inner = tpl[6:-6, 6:-6]
    return float(cv2.matchTemplate(cell, inner, cv2.TM_CCOEFF_NORMED).max())


def read_cell(ink, full):
    """ink: darkness map of one cell. full: the darkness of a solid segment in this photo.
    Returns (digit or '' for blank, confidence)."""
    level = {k: float(np.percentile(ink[y0:y1, x0:x1], 60)) for k, (x0, y0, x1, y1) in SEG.items()}
    scores = sorted(((_best_shift(ink, t), d) for d, t in TEMPLATES.items()), reverse=True)
    (top, digit), (second, _) = scores[0], scores[1]
    # On real photos digits score 0.74 or more and empty cells 0.29 or less.
    if top < 0.5 and max(level.values()) < 0.55 * full:
        return "", 1.0
    # Second opinion: which on/off segment pattern splits the levels best?
    def split(d):
        on = [level[s] for s in level if s in DIGITS[d]]
        off = [level[s] for s in level if s not in DIGITS[d]] or [0.0]
        return np.mean(on) - np.mean(off) + (min(on) - max(off))
    agree = max(DIGITS, key=split) == digit
    conf = max(0.0, min(1.0, (top - 0.45) / 0.35)) * min(1.0, (top - second) / 0.05)
    return digit, conf if agree else conf * 0.4


class MeterReader:
    """Calibration JSON: cells = [[x0, y0, x1, y1], ...] left to right in reference-photo pixels,
    decimals = digits after the point, dot = [x, y] centre of the decimal point."""

    def __init__(self, reference: Path, calibration: Path):
        self.cal = json.loads(Path(calibration).read_text())
        ref = cv2.imread(str(reference), cv2.IMREAD_GRAYSCALE)
        if ref is None:
            raise ReadError("reference photo missing")
        self.size = ref.shape[::-1]
        self.sift = cv2.SIFT_create(3000, contrastThreshold=0.01)
        self.kp, self.desc = self._features(ref)

    def _features(self, grey):
        k, d = self.sift.detectAndCompute(cv2.resize(grey, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), None)
        return np.float32([p.pt for p in k]) * 2, d

    def align(self, grey):
        kp, desc = self._features(grey)
        if desc is None or len(kp) < 12:
            raise ReadError("too dark or blurred to find the meter")
        pairs = cv2.BFMatcher().knnMatch(desc, self.desc, k=2)
        good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
        if len(good) < 12:
            raise ReadError("meter not found in the photo")
        H, mask = cv2.findHomography(kp[[m.queryIdx for m in good]], self.kp[[m.trainIdx for m in good]], cv2.RANSAC, 6)
        inliers = 0 if mask is None else int(mask.sum())
        if H is None or inliers < 12:
            raise ReadError("meter not found in the photo")
        scale = abs(np.linalg.det(H[:2, :2])) ** 0.5
        if not 0.3 < scale < 4:
            raise ReadError("meter position is not plausible")
        return H, inliers

    def read(self, jpeg: bytes):
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ReadError("damaged photo")
        grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        if grey.mean() < 12:
            raise ReadError("photo is black")
        H, inliers = self.align(grey)
        cells = self.cal["cells"]
        x0, x1 = min(c[0] for c in cells), max(c[2] for c in cells)
        y0, y1 = min(c[1] for c in cells), max(c[3] for c in cells)
        sx, sy = CW / np.mean([c[2] - c[0] for c in cells]), CH / np.mean([c[3] - c[1] for c in cells])
        m = 40  # margin in strip pixels
        S = np.array([[sx, 0, m - x0 * sx], [0, sy, m - y0 * sy], [0, 0, 1]])
        w, h = int((x1 - x0) * sx) + 2 * m, int((y1 - y0) * sy) + 2 * m
        strip = cv2.warpPerspective(grey, S @ H, (w, h), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
        seen = cv2.warpPerspective(np.full_like(grey, 255), S @ H, (w, h))
        crop = cv2.warpPerspective(img, S @ H, (w, h), flags=cv2.INTER_AREA)
        smooth = cv2.GaussianBlur(strip, (0, 0), 2)
        # Closing removes strokes and leaves the backlight; subtracting gives the ink.
        paper = cv2.morphologyEx(smooth, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (31, 31)))
        ink = cv2.GaussianBlur(paper, (0, 0), 6).astype(np.float32) - smooth.astype(np.float32)
        ink = np.clip(ink, 0, None)
        parts = []
        for c in cells:
            cx, cy = round((c[0] - x0) * sx) + m, round((c[1] - y0) * sy) + m
            box = (slice(cy - PAD, cy + CH + PAD), slice(cx - PAD, cx + CW + PAD))
            parts.append((ink[box], float((seen[box] > 0).mean())))
        full = max(float(np.percentile(p, 93)) for p, v in parts if v > 0.98) if any(v > 0.98 for _, v in parts) else 0
        if full < 6:
            raise ReadError("no digits visible")
        text, conf, hidden = [], [], False
        for p, v in parts:
            if v < 0.98:
                hidden = True
                text.append("")
                continue
            d, q = read_cell(p, full)
            text.append(d)
            conf.append(q)
        digits = "".join(t or " " for t in text).lstrip()
        dec = self.cal["decimals"]
        if " " in digits or len(digits) < dec + 1:
            raise ReadError(f"unclear digits: '{digits}'")
        dx, dy = self.cal["dot"]
        dx, dy = round((dx - x0) * sx) + m, round((dy - y0) * sy) + m
        dot = float(ink[dy - 5:dy + 6, dx - 5:dx + 6].mean()) / full
        if dot < 0.25:
            raise ReadError("no decimal point: this is not the balance screen")
        n = len(digits)
        used = [q for t, q in zip([t for t, (_, v) in zip(text, parts) if v >= 0.98], conf) if t][-n:]
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 85])
        # For people: the same ink the reader uses, dark on an even display colour.
        dark = np.clip((ink / full - 0.12) / 0.6, 0, 1)[m - 22:h - m + 22, :, None]
        clean = np.float32([152, 178, 166]) * (1 - dark) + np.float32([24, 30, 26]) * dark
        ok2, buf2 = cv2.imencode(".jpg", clean.astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 90])
        return {"kwh": int(digits) / 10 ** dec, "text": digits[:-dec] + "." + digits[-dec:], "confidence": round(min(used), 3),
                "cells": [round(q, 2) for q in used], "matches": inliers, "left_hidden": hidden, "dot": round(dot, 2),
                "crop": buf.tobytes() if ok else b"", "clean": buf2.tobytes() if ok2 else b""}
