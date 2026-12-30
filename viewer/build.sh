#!/usr/bin/env bash
# Builds the signed viewer APK with the plain SDK tools (no Gradle).
# SERVER_URL is your dashboard, such as https://energy.example.com
# Needs ANDROID_HOME with build-tools and a platform. KEYSTORE and KEYSTORE_PASS choose the signing key.
set -euo pipefail
cd "$(dirname "$0")"
BT=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)
JAR=$(ls "$ANDROID_HOME"/platforms/*/android.jar | sort -V | tail -1)
: "${KEYSTORE:?set KEYSTORE}" "${KEYSTORE_PASS:?set KEYSTORE_PASS}"; export KEYSTORE_PASS
SCHEME=https; [ "${ALLOW_HTTP:-}" = 1 ] && SCHEME="https?"  # plain HTTP only for emulator tests
[[ "${SERVER_URL:?set SERVER_URL}" =~ ^$SCHEME://[a-zA-Z0-9.:-]+$ ]] || { echo "SERVER_URL must look like https://energy.example.com"; exit 1; }
rm -rf build; mkdir -p build/classes build/gen; cp -r res build/res; cp AndroidManifest.xml build/
if [ "$SCHEME" != https ]; then sed -i 's/usesCleartextTraffic="false"/usesCleartextTraffic="true"/' build/AndroidManifest.xml; fi
sed -i "s#SERVER_URL#$SERVER_URL#" build/res/values/values.xml
"$BT/aapt2" compile --dir build/res -o build/res.zip
"$BT/aapt2" link -I "$JAR" --manifest build/AndroidManifest.xml --java build/gen -o build/base.apk build/res.zip
javac -nowarn -Xlint:-options -source 8 -target 8 -bootclasspath "$JAR:$BT/core-lambda-stubs.jar" -d build/classes $(find src build/gen -name '*.java')
"$BT/d8" --release --min-api 26 --lib "$JAR" --output build $(find build/classes -name '*.class')
(cd build && zip -qj base.apk classes.dex)
"$BT/zipalign" -f 4 build/base.apk build/aligned.apk
"$BT/apksigner" sign --ks "$KEYSTORE" --ks-pass env:KEYSTORE_PASS --out build/energyvision-viewer.apk build/aligned.apk
"$BT/apksigner" verify --min-sdk-version 26 build/energyvision-viewer.apk
ls -l build/energyvision-viewer.apk
