#!/bin/bash
# Builds a Windows program (.exe) from a Rattle source file, on x86-64 Linux or WSL 2. For an Android app, see android/build-apk.sh.
#   ./build.sh examples/hello.rt            makes hello.exe
#   ./build.sh examples/clicks.rt my-app    makes my-app.exe
#   TARGET=x86_64-linux ./build.sh FILE     makes a Linux program
#   TARGET=aarch64-linux ./build.sh FILE    makes one for ARM64 Linux, and for Android's command line
# A program of several files: give the file with `main`; the others are found through its `mod` lines.
set -e
KIT="$(cd "$(dirname "$0")" && pwd)"
[ -f "$1" ] || { sed -n '2,7p' "$0"; exit 2; }
SOURCE="$1"; NAME="${2:-$(basename "${SOURCE%.*}")}"; TARGET="${TARGET:-x86_64-windows}"
CRATE="$(basename "$NAME" | tr -c 'A-Za-z0-9_\n' '_')"
CRATES=core,os,access,global,alloc,heap,std; USES=core,std; LIBS=()
if [ "$TARGET" = aarch64-linux ]; then
  # The library is compiled along, from its source: about a second.
  below=
  for c in ${CRATES//,/ }; do LIBS+=("$c=$KIT/library/$c/src/lib.rt$below"); below="$below,$c"; done
else
  for c in ${CRATES//,/ }; do LIBS+=("$c=$KIT/lib/$c.rti"); done
fi
[ "$TARGET" = x86_64-windows ] && OUT="$NAME.exe" || OUT="$NAME"
# The windows crate has no Linux version, so it is added only to a program that uses it.
if grep -rqE --include='*.rt' '(^|[^A-Za-z0-9_.:])windows::' "$SOURCE" $(sed -nE 's/^ *(pub )?mod .*/yes/p' "$SOURCE" | head -1 | sed "s|yes|$(dirname "$SOURCE")|"); then
  LIBS+=("windows=$KIT/windows/src/lib.rt,core,std"); CRATES=$CRATES,windows; USES=$USES,windows
fi
"$KIT/rattle" build --unproved --target "$TARGET" --crate-name "$CRATE" --output "$OUT" --library-crates "$CRATES" "${LIBS[@]}" "$CRATE=$SOURCE,$USES"
echo "$OUT"
