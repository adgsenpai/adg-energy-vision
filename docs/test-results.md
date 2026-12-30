# Test results (30 December 2026, real phone)

Tests use USB port forwarding unless they say Wi-Fi.

| Test | Result |
|---|---|
| APK size | About 29 KB |
| Full-size photo | 2592x1944, 0.55 s |
| Photo and video with the screen off | Pass |
| Request without the token | Rejected (401) |
| Invalid settings, oversized headers, POST without the header | Rejected |
| Fourth simultaneous video viewer | Rejected (503), limit is 3 |
| Video rate with 3 viewers in a dark room, one photo taken | 26 frames in 10 s; configured for 5 per second |
| Starts by itself after a reboot | Pass, healthy after 106 s |
| Joining Wi-Fi | Failed at first (dropped after about 4 s, driver reason 196), later connected. Cause not established |
| Full-size photo over Wi-Fi | About 0.6 s |
| Server reaches the phone over the local network | Pass |

## First 15-minute run: failed

- Every photo was marked "incomplete". The check was wrong: Samsung pads files after the JPEG end marker. The test now decodes each photo.
- One request returned 503 when the camera stopped sending frames. The app restarted the camera by itself. Cause not established.
- Memory rose from about 8 MB to 64 MB. The app queued three extra preview buffers after every photo. Fixed.

After the fix: 43 of 43 photos decoded in a burst of about one per second over Wi-Fi, and memory stayed between 6 and 8 MB.

## One hour over Wi-Fi: passed (30 December 2026)

One full-size photo every 15 seconds, each fully decoded.

| Measure | Result |
|---|---|
| Photos | 240 of 240 |
| Time per photo | Median 0.93 s, slowest 2.72 s |
| Camera restarts | 0 |
| App memory | 8.3 to 10.2 MB, no upward trend |
| Battery temperature | 38.1 C at most |
| Battery, on USB power | 47% to 68% |

The first 15 minutes also count as the 15-minute test.

## Version 0.1.1: video rate and recovery (30 December 2026)

| Test | Result |
|---|---|
| Video rate, set to 5 per second | 4.15 before the fix, 4.99 after |
| App process killed, 3 times in a row | Back by itself in 4.4, 2.5 and 4.0 s, with a good photo each time |
| Wi-Fi turned off on the phone | App turned it back on; reachable again after 131 s (it waits 2 minutes first) |

- Video was slow because the app skipped frames when the sensor's rate was not a multiple of the chosen rate. The sensor slows down in dim light (8.3 per second here), so a dark scene can still be slower than the setting. `/status` now reports `camera_fps`.
- The phone stayed on a distant access point (-85 dBm) while a near one was available (-36 dBm). Turning Wi-Fi off and on moved it to the near one (-42 dBm). The app does not fix this by itself yet.
- `svc wifi disable` is killed on this phone, so the test uses an adb-only option in `ProvisionReceiver`.

## Reading the real meter (30 December 2026)

The phone was placed in front of a Landis+Gyr prepaid meter. It was too close for its fixed focus, so the photos are blurred. The reference photo used for calibration is one of the photos below.

| Test | Result |
|---|---|
| Photos read | 16 of 16, over 15 minutes |
| Checked by eye | 14 of 14 correct; the display showed the digits 0, 1, 4, 5 and 9 |
| Lowest confidence | 0.76 (0.6 is needed) |
| Time to read one photo | About 0.1 s on a laptop |
| Real digits against empty cells | Correlation 0.74 or more against 0.29 or less |
| Wi-Fi at the meter | -92 dBm, very weak; photos took 1 to 14 s |

This is a small sample from one meter and one evening. Later that evening 8 and 7 were read correctly too; 8 had the lowest confidence (0.56 to 0.77) and some photos of it were refused and retaken. The digits 3 and 6 have only been tested on synthetic pictures. No real top-up has been seen yet.

## Server and Android app

- 45 automatic tests pass, including synthetic pictures that are moved, rotated, scaled, darker, noisier and more blurred.
- Daily, weekly and monthly PDFs were checked by eye with made-up data and by test with known use.
- Live video from the real camera in a desktop browser: 4.7 pictures a second.
- Alert emails were accepted by the receiving mail servers for all recipients.
- On an Android 14 emulator the app signed in, and showed a critical and a high-use notification while in the background. Not yet tested on a real phone.
- The forecast and high-use models have only been tested on made-up data. They start when there is enough real history.

Not finished yet: 24-hour run (started 30 December 2026), real router restart and overheating shutdown.
