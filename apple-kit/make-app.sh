#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Makes an app for macOS, iPhone and iPad from what build.sh made. Runs on a Mac.
#   ./make-app.sh macos PROGRAM ID "NAME"               such as  ./make-app.sh macos tasks com.example.tasks "My tasks"
#   ./make-app.sh ios-simulator PROGRAM ID "NAME"       for the simulator of Xcode
#   ./make-app.sh ios PROGRAM ID "NAME"                 for a phone, with SIGN and PROFILE
# PROGRAM is made on Windows, Linux or a Mac with TARGET=aarch64-macos, aarch64-ios-simulator or aarch64-ios.
# In the environment:
#   VERSION, CODE  the app's version, such as 1.2, and its number (default: 1.0 and 1)
#   SIGN           your signing identity, such as "Apple Distribution: ..." (default: none, which is enough on this Mac)
#   PROFILE        for ios, the .mobileprovision file from Apple's developer site
#   ICON           a square .png of 1024 pixels
# macOS needs only Apple's command line tools (xcode-select --install); iOS needs Xcode.
set -e
KIND="$1"; [ -f "$2" ] && [ "$4" ] || { sed -n '6,18p' "$0"; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"; PROGRAM="$2"; ID="$3"; NAME="$4"; APP="$NAME.app"; VERSION="${VERSION:-1.0}"; CODE="${CODE:-1}"
[[ "$ID" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Not an identifier: $ID"; exit 1; }
rm -rf "$APP"
plist() { /usr/libexec/PlistBuddy -c "$1" "$INFO" > /dev/null; }
common() {
  plist "Add :CFBundleIdentifier string $ID"; plist "Add :CFBundleExecutable string host"; plist "Add :CFBundlePackageType string APPL"
  plutil -insert CFBundleName -string "$NAME" "$INFO"; plutil -insert CFBundleDisplayName -string "$NAME" "$INFO"
  plist "Add :CFBundleShortVersionString string $VERSION"; plist "Add :CFBundleVersion string $CODE"; plist "Add :CFBundleInfoDictionaryVersion string 6.0"
  # The app may talk to itself without TLS, and to nobody else.
  plist "Add :NSAppTransportSecurity:NSAllowsLocalNetworking bool true"
}
if [ "$KIND" = macos ]; then
  mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"; INFO="$APP/Contents/Info.plist"; common
  plist "Add :LSMinimumSystemVersion string 11.0"; plist "Add :NSHighResolutionCapable bool true"
  clang -O2 -fobjc-arc -arch arm64 -mmacosx-version-min=11.0 -framework Cocoa -framework WebKit -o "$APP/Contents/MacOS/host" "$HERE/host/macos.m"
  cp "$PROGRAM" "$APP/Contents/MacOS/program"; chmod +x "$APP/Contents/MacOS/program"
  if [ "$ICON" ]; then
    S="$(mktemp -d)/icon.iconset"; mkdir "$S"
    for n in 16 32 128 256 512; do sips -z $n $n "$ICON" --out "$S/icon_${n}x$n.png" > /dev/null; sips -z $((2 * n)) $((2 * n)) "$ICON" --out "$S/icon_${n}x$n@2x.png" > /dev/null; done
    iconutil -c icns -o "$APP/Contents/Resources/icon.icns" "$S"; plist "Add :CFBundleIconFile string icon"
  fi
  codesign --force --options runtime ${SIGN:+--timestamp} --sign "${SIGN:--}" "$APP/Contents/MacOS/program"
  codesign --force --options runtime ${SIGN:+--timestamp} --sign "${SIGN:--}" "$APP"
else
  case "$KIND" in
    ios) KIT=iphoneos; WHAT=arm64-apple-ios14.0; PLATFORM=iPhoneOS ;;
    ios-simulator) KIT=iphonesimulator; WHAT=arm64-apple-ios14.0-simulator; PLATFORM=iPhoneSimulator ;;
    *) echo "Unknown kind: $KIND"; exit 1 ;;
  esac
  # The library's own name has to be the framework's: build it as `program`.
  LIB="$(basename "$PROGRAM")"; F="$APP/Frameworks/$LIB.framework"; mkdir -p "$F"; INFO="$APP/Info.plist"; common
  plist "Add :MinimumOSVersion string 14.0"; plist "Add :CFBundleSupportedPlatforms array"; plist "Add :CFBundleSupportedPlatforms:0 string $PLATFORM"
  plist "Add :UIDeviceFamily array"; plist "Add :UIDeviceFamily:0 integer 1"; plist "Add :UIDeviceFamily:1 integer 2"
  plist "Add :UILaunchScreen dict"; plist "Add :LSRequiresIPhoneOS bool true"; plist "Add :UIRequiredDeviceCapabilities array"; plist "Add :UIRequiredDeviceCapabilities:0 string arm64"
  plist "Add :UISupportedInterfaceOrientations array"; n=0
  for o in Portrait LandscapeLeft LandscapeRight PortraitUpsideDown; do plist "Add :UISupportedInterfaceOrientations:$n string UIInterfaceOrientation$o"; n=$((n + 1)); done
  cp "$PROGRAM" "$F/$LIB"; chmod +x "$F/$LIB"
  xcrun -sdk $KIT clang -O2 -fobjc-arc -target $WHAT -framework UIKit -framework WebKit -Wl,-rpath,@executable_path/Frameworks -o "$APP/host" "$HERE/host/ios.m" "$F/$LIB"
  MAIN="$INFO"; INFO="$F/Info.plist"
  plist "Add :CFBundleIdentifier string $ID.$LIB"; plist "Add :CFBundleExecutable string $LIB"; plist "Add :CFBundleName string $LIB"; plist "Add :CFBundlePackageType string FMWK"
  plist "Add :CFBundleShortVersionString string $VERSION"; plist "Add :CFBundleVersion string $CODE"; plist "Add :MinimumOSVersion string 14.0"
  plist "Add :CFBundleSupportedPlatforms array"; plist "Add :CFBundleSupportedPlatforms:0 string $PLATFORM"; INFO="$MAIN"
  if [ "$ICON" ]; then
    S="$(mktemp -d)"; A="$S/A.xcassets/AppIcon.appiconset"; mkdir -p "$A"; cp "$ICON" "$A/icon.png"
    echo '{"images":[{"filename":"icon.png","idiom":"universal","platform":"ios","size":"1024x1024"}],"info":{"author":"rattle","version":1}}' > "$A/Contents.json"
    xcrun actool "$S/A.xcassets" --compile "$APP" --platform $KIT --minimum-deployment-target 14.0 --app-icon AppIcon --output-partial-info-plist "$S/part.plist" > /dev/null
    /usr/libexec/PlistBuddy -c "Merge $S/part.plist" "$INFO" > /dev/null
  fi
  RIGHTS=()
  if [ "$PROFILE" ]; then
    cp "$PROFILE" "$APP/embedded.mobileprovision"; R="$(mktemp)"; security cms -D -i "$PROFILE" | plutil -extract Entitlements xml1 -o "$R" -
    # A profile may be for many apps, and this is one.
    TEAM="$(/usr/libexec/PlistBuddy -c 'Print :com.apple.developer.team-identifier' "$R")"; /usr/libexec/PlistBuddy -c "Set :application-identifier $TEAM.$ID" "$R"; RIGHTS=(--entitlements "$R")
  fi
  codesign --force --sign "${SIGN:--}" "$F"; codesign --force "${RIGHTS[@]}" --sign "${SIGN:--}" "$APP"
  if [ "$KIND" = ios ] && [ "$PROFILE" ]; then W="$(mktemp -d)"; mkdir "$W/Payload"; cp -R "$APP" "$W/Payload/"; O="$PWD/$NAME.ipa"; rm -f "$O"; (cd "$W" && zip -qry "$O" Payload); echo "$NAME.ipa"; fi
fi
codesign --verify --strict "$APP"; echo "$APP"
