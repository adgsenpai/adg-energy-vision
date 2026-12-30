#!/usr/bin/env bash
# Hides apps the camera does not need. Nothing is uninstalled and app data stays.
# Usage: SERIAL=... debloat.sh          Undo: SERIAL=... debloat.sh undo
set -euo pipefail
S=${SERIAL:?set SERIAL}
[ "$(adb -s "$S" shell getprop ro.product.device | tr -d '\r')" = j1minilte ] || { echo "not a j1minilte, stopping"; exit 1; }
PK="com.adobe.reader com.asus.filemanager com.facebook.orca com.google.android.apps.books com.google.android.calculator
com.google.android.instantapps.supervisor com.macropinch.pearl com.microsoft.office.excel com.microsoft.office.powerpoint
com.microsoft.office.word com.news24.ui.core com.sec.android.easyMover com.touchtype.swiftkey com.twitter.android com.ubercab
com.whatsapp za.co.altech.netstar.safeandsound za.co.reward com.android.chrome com.android.vending com.facebook.appmanager
com.facebook.katana com.facebook.system com.google.android.apps.docs com.google.android.apps.maps com.google.android.apps.photos
com.google.android.backuptransport com.google.android.feedback com.google.android.gm com.google.android.gms
com.google.android.googlequicksearchbox com.google.android.music com.google.android.partnersetup com.google.android.talk
com.google.android.tts com.google.android.videos com.google.android.youtube com.google.android.syncadapters.calendar
com.google.android.syncadapters.contacts com.hancom.office.viewer com.samsung.android.app.memo com.samsung.android.email.composer
com.samsung.android.email.provider com.samsung.android.email.sync com.samsung.android.email.ui com.samsung.android.email.widget
com.samsung.android.scloud.backup com.samsung.android.scloud.sync com.samsung.android.video com.samsung.SMT
com.sec.android.app.billing com.sec.android.app.fm com.sec.android.app.music com.sec.android.app.samsungapps
com.sec.android.app.sbrowser com.sec.android.app.voicerecorder com.sec.android.Kies com.sec.android.widgetapp.ap.hero.accuweather
com.sec.android.widgetapp.SPlannerAppWidget com.sec.spp.push com.android.dreams.basic com.android.dreams.phototable"
# This firmware refuses "pm disable-user" from adb, but allows "pm hide", which stops an app fully and keeps its data.
if [ "${1:-}" = undo ]; then C=unhide; W=false; else C=hide; W=true
  adb -s "$S" shell "ime enable com.sec.android.inputmethod/.SamsungKeypad; ime set com.sec.android.inputmethod/.SamsungKeypad" </dev/null >/dev/null; fi
OUT=$(adb -s "$S" shell "for p in $(echo $PK); do pm $C \$p 2>&1; done" </dev/null | tr -d '\r')
echo "$C: $(grep -c "hidden state: $W" <<<"$OUT") of $(echo $PK | wc -w)"
grep -v "hidden state: $W" <<<"$OUT" || true
