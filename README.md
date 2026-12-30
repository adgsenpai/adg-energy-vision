# ADG Energy Vision

Turns an old Samsung Galaxy J1 Mini into a camera that reads a prepaid electricity meter.

**Status:** the Android camera app works on the real phone over USB and Wi-Fi. Long stability tests, the server, dashboard and meter reading are not done yet.

- [Hardware and operating system decision](docs/hardware.md)
- [Test results](docs/test-results.md)

## Build and install the camera app

```sh
export ANDROID_HOME=/path/to/sdk KEYSTORE=/path/to/release.keystore KEYSTORE_PASS=...
android/build.sh
SERIAL=<adb serial> TOKEN_FILE=token.txt SSID_FILE=ssid.txt PSK_FILE=psk.txt \
  scripts/provision.sh android/build/energyvision-camera.apk
```

The token (16 to 128 letters, digits, `-` or `_`) is the API password. Send it as `Authorization: Bearer TOKEN`, or as the
password in a browser. POST requests also need an `X-EnergyVision: 1` header. The API is plain HTTP: keep the phone on a private network.

Made with love by ADGSTUDIOS
