#!/usr/bin/env bash
# Builds a signed APK with the plain SDK tools (no Gradle).
# Needs ANDROID_HOME with build-tools and a platform. KEYSTORE and KEYSTORE_PASS choose the signing key.
set -euo pipefail
cd "$(dirname "$0")"
BT=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)
JAR=$(ls "$ANDROID_HOME"/platforms/*/android.jar | sort -V | tail -1)
: "${KEYSTORE:?set KEYSTORE}" "${KEYSTORE_PASS:?set KEYSTORE_PASS}"; export KEYSTORE_PASS
rm -rf build; mkdir -p build/classes
"$BT/aapt2" compile --dir res -o build/res.zip
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml -A assets -o build/base.apk build/res.zip
javac -nowarn -Xlint:-options -source 8 -target 8 -bootclasspath "$JAR:$BT/core-lambda-stubs.jar" -d build/classes $(find src -name '*.java')
"$BT/d8" --release --min-api 22 --lib "$JAR" --output build $(find build/classes -name '*.class')
(cd build && zip -qj base.apk classes.dex)
"$BT/zipalign" -f 4 build/base.apk build/aligned.apk
"$BT/apksigner" sign --ks "$KEYSTORE" --ks-pass env:KEYSTORE_PASS --out build/energyvision-camera.apk build/aligned.apk
"$BT/apksigner" verify --min-sdk-version 22 build/energyvision-camera.apk
ls -l build/energyvision-camera.apk
