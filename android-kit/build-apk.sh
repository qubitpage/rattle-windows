#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Makes an Android app (.apk) from a Rattle program, on x86-64 Linux or WSL 2.
#   ./build-apk.sh SOURCE.rt PACKAGE "LABEL"          such as  ./build-apk.sh examples/tasks.rt com.example.tasks "My tasks"
# In the environment:
#   ANDROID_HOME   the Android SDK, with build-tools and a platform (default: ~/android)
#   VERSION, CODE  the app's version, such as 1.2, and its number (default: 1.0 and 1)
#   ABIS           arm64-v8a for phones, x86_64 for emulators and Chromebooks (default: both)
#   ICON           a .png to use as the icon
#   AAB            1 to make an .aab for Google Play too; it needs bundletool.jar in $ANDROID_HOME/bundletool, or at $BUNDLETOOL
#   KEYSTORE, KEY_ALIAS, KEYSTORE_PASS   your signing key (default: a key for tests, which Google Play refuses)
set -e
[ -f "$1" ] && [ "$3" ] || { sed -n '5,14p' "$0"; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"; SOURCE="$(realpath "$1")"; PACKAGE="$2"; LABEL="$3"; NAME="$(basename "${SOURCE%.*}")"
SDK="${ANDROID_HOME:-$HOME/android}"; TOOLS="$(ls -d "$SDK"/build-tools/* | sort -V | tail -1)"; JAR="$(ls "$SDK"/platforms/android-*/android.jar | sort -V | tail -1)"
[ -x "$TOOLS/aapt2" ] && [ -f "$JAR" ] || { echo "No Android SDK in $SDK: install build-tools and a platform, or set ANDROID_HOME"; exit 1; }
[[ "$PACKAGE" =~ ^[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*)+$ ]] || { echo "Not a package name: $PACKAGE"; exit 1; }
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
for abi in ${ABIS:-arm64-v8a x86_64}; do
  case "$abi" in arm64-v8a) target=aarch64-linux ;; x86_64) target=x86_64-linux ;; *) echo "Unknown ABI: $abi"; exit 1 ;; esac
  mkdir -p "$W/apk/lib/$abi"; TARGET=$target "$HERE/../build.sh" "$SOURCE" "$W/$NAME-$abi" > "$W/log" 2>&1 || { cat "$W/log"; exit 1; }
  mv "$W/$NAME-$abi" "$W/apk/lib/$abi/libmain.so"
done
cp -r "$HERE/host/res" "$W/res"; [ -z "$ICON" ] || { rm "$W/res/drawable/icon.xml"; cp "$ICON" "$W/res/drawable/icon.png"; }
quoted="$(printf '%s' "$LABEL" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/"/\&quot;/g; s/[\\&|]/\\&/g')"
sed "s|@PACKAGE@|$PACKAGE|; s|@LABEL@|$quoted|; s|@VERSION@|${VERSION:-1.0}|; s|@CODE@|${CODE:-1}|" "$HERE/host/AndroidManifest.xml" > "$W/AndroidManifest.xml"
"$TOOLS/aapt2" compile --dir "$W/res" -o "$W/res.zip"
"$TOOLS/aapt2" link -o "$W/base.apk" -I "$JAR" --manifest "$W/AndroidManifest.xml" "$W/res.zip"
if [ -f "$HERE/host/classes.dex" ]; then cp "$HERE/host/classes.dex" "$W/apk/"; else
  mkdir "$W/classes"; javac -nowarn --release 17 -cp "$JAR" -d "$W/classes" $(find "$HERE/host/src" -name '*.java') 2>&1 | grep -v '^Note' || true
  "$TOOLS/d8" --release --min-api 29 --lib "$JAR" --output "$W/apk" $(find "$W/classes" -name '*.class')
fi
(cd "$W/apk" && zip -q -X -r ../base.apk .)
"$TOOLS/zipalign" -f -P 16 4 "$W/base.apk" "$W/aligned.apk" 2>/dev/null || "$TOOLS/zipalign" -f 4 "$W/base.apk" "$W/aligned.apk"
if [ -z "$KEYSTORE" ]; then
  KEYSTORE="$HERE/test.keystore"; KEY_ALIAS=test; KEYSTORE_PASS=android
  [ -f "$KEYSTORE" ] || keytool -genkeypair -keystore "$KEYSTORE" -storepass android -alias test -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=For tests only" 2>/dev/null
fi
export KEYSTORE_PASS; if [ "$AAB" = 1 ]; then
  BUNDLETOOL="${BUNDLETOOL:-$SDK/bundletool/bundletool.jar}"
  [ -f "$BUNDLETOOL" ] || { echo "No $BUNDLETOOL: download it from github.com/google/bundletool/releases"; exit 1; }
  "$TOOLS/aapt2" link --proto-format -o "$W/proto.zip" -I "$JAR" --manifest "$W/AndroidManifest.xml" "$W/res.zip"
  mkdir "$W/base" && (cd "$W/base" && unzip -q ../proto.zip && mkdir manifest dex && mv AndroidManifest.xml manifest/ && cp ../apk/classes.dex dex/ && cp -r ../apk/lib lib && zip -q -X -r ../base.zip .)
  # The host app starts the program as a file of its own, so the phone has to unpack it.
  echo '{"optimizations":{"uncompressNativeLibraries":{"enabled":false}}}' > "$W/config.json"
  rm -f "$NAME.aab"; java -jar "$BUNDLETOOL" build-bundle --modules="$W/base.zip" --config="$W/config.json" --output="$NAME.aab"
  jarsigner -keystore "$KEYSTORE" -storepass:env KEYSTORE_PASS -sigalg SHA256withRSA -digestalg SHA-256 "$NAME.aab" "$KEY_ALIAS" > "$W/log" 2>&1 || { cat "$W/log"; exit 1; }
  java -jar "$BUNDLETOOL" validate --bundle="$NAME.aab" > "$W/log" || { cat "$W/log"; exit 1; }
  echo "$NAME.aab ($(du -k "$NAME.aab" | cut -f1) KB)"
fi
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-key-alias "$KEY_ALIAS" --ks-pass env:KEYSTORE_PASS --out "$NAME.apk" "$W/aligned.apk"
rm -f "$NAME.apk.idsig"; "$TOOLS/apksigner" verify "$NAME.apk"; echo "$NAME.apk ($(du -k "$NAME.apk" | cut -f1) KB)"
