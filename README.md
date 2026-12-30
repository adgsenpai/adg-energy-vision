# ADG Energy Vision

An old Samsung Galaxy J1 Mini watches a prepaid electricity meter. A small server reads the number with computer vision,
shows usage per hour, and warns you before the power runs out. No meter API and no wiring.

Read [how it was built](https://adgstudios.co.za/blog/read-prepaid-electricity-meter-old-phone-opencv) on the ADGSTUDIOS blog.

![Dashboard with made-up data](docs/img/dashboard.png)

*Screenshots use made-up data.*

![Daily, weekly and monthly PDF reports](docs/img/report.png)

## What it does

- Reads the balance every 30 seconds and keeps the history in SQLite.
- Shows usage per hour, per day and per weekday, a heat map, a daily view, demand in kW and a forecast.
- Shows what you use per hour right now, and emails daily, weekly and monthly reports with a PDF.
- Warns at 200, 100 and 50 kWh (you can change these) by email and in the Android app.
- Learns what is normal for each hour and warns when you use far more.
- Detects top-ups, sudden falls, a hot or unplugged phone, and a camera that is offline or was moved.

```mermaid
flowchart LR
  M[Prepaid meter] -->|camera| P[Old Android phone<br>android/]
  P -->|private Wi-Fi, token| S[Server<br>server/]
  S --> D[(SQLite)]
  S --> E[Email]
  S -->|HTTPS, sign-in| W[Dashboard]
  S -->|HTTPS, sign-in| V[Android app<br>viewer/]
```

## Set it up

**1. Camera phone.** Tested on one phone only: SM-J105F with Android 5.1.1. Other phones need the device check in `provision.sh` changed.

```sh
export ANDROID_HOME=/path/to/sdk KEYSTORE=/path/to/release.keystore KEYSTORE_PASS=...
android/build.sh
SERIAL=<adb serial> TOKEN_FILE=token.txt SSID_FILE=ssid.txt PSK_FILE=psk.txt \
  scripts/provision.sh android/build/energyvision-camera.apk
```

**2. Server.** Copy `.env.example` to `.env` and fill it in.

```sh
docker compose build
echo 'your password' | docker compose run --rm -T app python -m server password   # goes into ADMIN_HASH
mkdir -p data/calibration   # see docs/calibration.md
docker compose up -d
```

The dashboard listens on `127.0.0.1:8098`. Put HTTPS in front of it, for example a Cloudflare Tunnel.

**3. Phone app with notifications.** `SERVER_URL=https://energy.example.com viewer/build.sh`. Copy the APK to `data/energy-vision.apk` and the sign-in page offers it for download.

**Just looking?** `pip install -r requirements.txt && DEMO=1 python -m server`, then open http://127.0.0.1:8000.

## More

- [How it works](docs/how-it-works.md): the vision steps, the formulas and the models
- [Calibration](docs/calibration.md): teach it your meter
- [Test results](docs/test-results.md): measured on the real phone and meter
- [Hardware and Android version](docs/hardware.md)

## Good to know

- The camera phone speaks plain HTTP. Keep it on a private network and never expose it to the internet.
- A phone charging for years is a fire risk. Remove one with a swollen battery, keep it cool, and never open or touch the meter's wiring.
- The balance moves in 0.1 kWh steps, so demand is an average between steps, not a live measurement.
- The Android app checks for alerts about every 15 minutes; Android may delay it further to save battery. Email is sent within about a minute of a reading.

MIT licence. The dashboard includes [Chart.js](https://www.chartjs.org) (MIT).

Made with love by ADGSTUDIOS
