#!/bin/bash
# Builds a Windows program (.exe) from a Rattle source file, on x86-64 Linux or WSL 2. On Windows itself, use build.cmd.
#   ./build.sh examples/hello.rt            makes hello.exe
#   ./build.sh examples/clicks.rt my-app    makes my-app.exe
#   TARGET=x86_64-linux ./build.sh FILE     makes a Linux program
#   TARGET=aarch64-linux ./build.sh FILE    makes one for ARM64 Linux, and for Android's command line
#   TARGET=aarch64-macos ./build.sh FILE    makes one for a Mac with an Apple processor (FILE.dylib, if the name ends so)
#   TARGET=aarch64-ios ./build.sh FILE      makes a library for an iPhone app, see apple/GUIDE.md; also aarch64-ios-simulator
#   LEVEL=-O3 ./build.sh FILE               makes faster code, for a release
#   C="one.c two.c" ./build.sh FILE         links these C files too: for Windows as NAME-c.dll, which goes beside the .exe
#   DLLS="some.dll ucrtbase.dll:puts,atof"  with TARGET for Windows, DLLs to call: a file, a .def file, or a name and functions
#   CC, CFLAGS, LDFLAGS                     the C compiler and its options, such as LDFLAGS=-lz for a library of the system's
# A program of several files: give the file with `main`; the others are found through its `mod` lines.
set -e
KIT="$(cd "$(dirname "$0")" && pwd)"
[ -f "$1" ] || { sed -n '2,13p' "$0"; exit 2; }
SOURCE="$1"; NAME="${2:-$(basename "${SOURCE%.*}")}"; TARGET="${TARGET:-x86_64-windows}"
CRATE="$(basename "$NAME" | tr -c 'A-Za-z0-9_\n' '_')"
CRATES=core,os,access,global,alloc,heap,std; USES=core,std; LIBS=(); FOREIGN=()
if [ "${TARGET%%-*}" = aarch64 ]; then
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
rattle() { "$KIT/rattle" build --unproved $LEVEL --target "$TARGET" --crate-name "$CRATE" --output "$OUT" --library-crates "$CRATES" "$@" "${LIBS[@]}" "$CRATE=$SOURCE,$USES"; }
if [ "$TARGET" = x86_64-windows ]; then
  if [ "$C" ]; then
    ${CC:-x86_64-w64-mingw32-gcc} -O2 $CFLAGS -shared -static-libgcc -o "$NAME-c.dll" $C $LDFLAGS; FOREIGN+=(--dll "$NAME-c.dll")
  fi
  for d in $DLLS; do FOREIGN+=(--dll "$d"); done
elif [ "$C$LDFLAGS$CC" ]; then
  # The system's linker first makes an image of the C code and libc, and then the program joins it.
  W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT; [ "$TARGET" = aarch64-linux ] && cc=aarch64-linux-gnu-gcc || cc=cc
  rattle --imports-output "$W/imports.o"; ${CC:-$cc} -O2 $CFLAGS -o "$W/image" "$W/imports.o" $C $LDFLAGS; FOREIGN+=(--image "$W/image")
fi
rattle "${FOREIGN[@]}"
echo "$OUT"
