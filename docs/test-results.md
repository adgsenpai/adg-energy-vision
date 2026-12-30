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

Not finished yet: 24-hour run, router restart, process crash, overheating shutdown, and why video runs at about 2 to 3 frames per second instead of 5.
