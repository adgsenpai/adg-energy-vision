# Test results (30 December 2026, real phone, over USB port forwarding)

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
| Joining Wi-Fi | **Fail**: disconnected about 4 s after associating, driver reason 196 |

Not tested yet: anything over Wi-Fi, router restart, process crash, camera failure, overheating shutdown, 1-hour and 24-hour runs.
