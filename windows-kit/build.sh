#!/bin/bash
# Builds a Windows program (.exe) from a Rattle source file, on x86-64 Linux or WSL 2.
#   ./build.sh examples/hello.rt            makes hello.exe
#   ./build.sh examples/clicks.rt my-app    makes my-app.exe
#   TARGET=x86_64-linux ./build.sh FILE     makes a Linux program
# A program of several files: give the file with `main`; the others are found through its `mod` lines.
set -e
KIT="$(cd "$(dirname "$0")" && pwd)"
[ -f "$1" ] || { sed -n '2,6p' "$0"; exit 2; }
SOURCE="$1"; NAME="${2:-$(basename "${SOURCE%.*}")}"; TARGET="${TARGET:-x86_64-windows}"
CRATE="$(echo "$NAME" | tr -c 'A-Za-z0-9_\n' '_')"
CRATES=core,os,access,global,alloc,heap,std; USES=core,std; LIBS=()
for c in ${CRATES//,/ }; do LIBS+=("$c=$KIT/lib/$c.rti"); done
[ "$TARGET" = x86_64-windows ] && OUT="$NAME.exe" || OUT="$NAME"
# The windows crate has no Linux version, so it is added only to a program that uses it.
if grep -rq --include='*.rt' "windows::" "$SOURCE" $(sed -nE 's/^ *(pub )?mod .*/yes/p' "$SOURCE" | head -1 | sed "s|yes|$(dirname "$SOURCE")|"); then
  LIBS+=("windows=$KIT/windows/src/lib.rt,core,std"); CRATES=$CRATES,windows; USES=$USES,windows
fi
"$KIT/rattle" build --unproved --target "$TARGET" --crate-name "$CRATE" --output "$OUT" --library-crates "$CRATES" "${LIBS[@]}" "$CRATE=$SOURCE,$USES"
echo "$OUT"
