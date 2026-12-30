#!/usr/bin/env bash
# Installs the APK, sets the API token and optionally joins Wi-Fi.
# Usage: SERIAL=... TOKEN_FILE=... [SSID_FILE=... PSK_FILE=... [BSSID=...]] provision.sh app.apk
set -euo pipefail
A=(adb -s "${SERIAL:?set SERIAL}")
[ "$("${A[@]}" shell getprop ro.product.device | tr -d '\r')" = j1minilte ] || { echo "not a j1minilte, stopping"; exit 1; }
quote() { printf "'%s'" "$(sed "s/'/'\\\\''/g" "$1")"; }   # for the phone's shell
"${A[@]}" install -r "$1"
# 32 = FLAG_INCLUDE_STOPPED_PACKAGES, needed right after a first install.
CMD="am broadcast -f 32 -n za.co.adgstudios.energyvision/.ProvisionReceiver --es token $(quote "${TOKEN_FILE:?set TOKEN_FILE}")"
if [ -n "${SSID_FILE:-}" ]; then CMD+=" --es ssid $(quote "$SSID_FILE") --es psk $(quote "${PSK_FILE:?set PSK_FILE}")"; fi
if [ -n "${BSSID:-}" ]; then CMD+=" --es bssid $BSSID"; fi
OUT=$("${A[@]}" shell "$CMD")
case "$OUT" in *"result=1"*) echo "provisioned";; *) echo "provisioning failed"; exit 1;; esac
