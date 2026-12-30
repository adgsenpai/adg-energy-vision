#!/usr/bin/env python3
"""Soak test: a full-size photo every 15 s by default, telemetry to CSV. Usage: soak.py URL TOKEN_FILE MINUTES OUT.csv [INTERVAL_S]"""
import csv, io, json, sys, time, urllib.request
from PIL import Image  # python3-pil
url, token, minutes, out = sys.argv[1], open(sys.argv[2]).read().strip(), float(sys.argv[3]), sys.argv[4]
interval = float(sys.argv[5]) if len(sys.argv) > 5 else 15
def get(path):
    r = urllib.request.Request(url + path, headers={"Authorization": "Bearer " + token})
    return urllib.request.urlopen(r, timeout=20).read()
ok = bad = 0; temps = []; mem = []; end = time.time() + minutes * 60
with open(out, "w", newline="") as f:
    w = csv.writer(f); w.writerow("time photo_ok bytes seconds temp_c battery memory_kb restarts rssi error".split())
    while time.time() < end:
        t = time.time(); row = [round(t)]
        try:
            j = get("/snapshot"); dt = time.time() - t
            Image.open(io.BytesIO(j)).load()  # raises if damaged; Samsung pads files after the JPEG end marker
            s = json.loads(get("/status")); ok += 1
            temps.append(s["battery"]["temperature_c"]); mem.append(s["memory_kb"])
            row += [1, len(j), round(dt, 2), temps[-1], s["battery"]["percent"], mem[-1], s["camera"]["restarts"], s["wifi"]["rssi"], ""]
        except Exception as e:
            bad += 1; row += [0, "", "", "", "", "", "", "", repr(e)]
        w.writerow(row); f.flush(); time.sleep(max(0, interval - (time.time() - t)))
print(f"photos ok={ok} failed={bad}")
if temps: print(f"temp C first={temps[0]} max={max(temps)}; memory KB first={mem[0]} last={mem[-1]} max={max(mem)}")
sys.exit(bad > 0 or not ok)
