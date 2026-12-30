# Hardware and operating system

Read from the phone over adb.

| Item | Value |
|---|---|
| Model / codename | SM-J105F / j1minilte |
| Chipset | Spreadtrum SC9830I, 4 x Cortex-A7, 32-bit ARMv7 |
| Memory | 941,884 kB |
| Firmware | Android 5.1.1 (API 22), J105FXXU0AQF2, security patch 2017-06-01 |
| Kernel | 3.10.65 |
| Rear camera | Up to 2592x1944 photos, 1280x960 preview, fixed focus, no flash or torch |
| Exposure compensation | -4 to +4, in steps of 0.5 EV |
| Hardware video encoder | `OMX.sprd.h264.encoder` is listed (not tested) |
| Battery | Reports health "good". Not physically inspected yet |

Bootloader lock status was not determined: Android does not report it here.

## Why it stays on Android 5.1.1

- The one published LineageOS build found for this phone (14.1, October 2022) lists "Camera" under
  [known issues](https://irawansprjkt.my.id/posts/2022-10-26-lineageos-j1minilte).
- [trefeon/j105f](https://github.com/trefeon/j105f) is porting LineageOS and Linux to it, but says nothing has been flashed yet.
- The 4PDA thread could not be read (HTTP 403), so it may list builds not considered here.

A camera appliance needs a working camera, and the stock system has one. Nothing was flashed or wiped.

Because focus is fixed, the distance to the meter matters. Because there is no flash, a dark meter box needs its own light.
