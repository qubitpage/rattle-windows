#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Builds Rattle's own test programs twice from the same source, for Linux and for Windows, runs the Linux ones here
# and packs the Windows ones with what they have to print. compare.ps1 then runs them on a Windows PC.
#   conformance.sh KIT OUT        KIT: a folder with rattle, lib/ and windows/, such as the ready-made kit
set -u
HERE="$(cd "$(dirname "$0")/../.." && pwd)"; KIT="$(realpath "$1")"; mkdir -p "$2"; OUT="$(realpath "$2")"
rm -rf "$OUT/win" "$OUT/linux" "$OUT/src"; mkdir -p "$OUT/win" "$OUT/linux" "$OUT/src"
CRATES=core,os,access,global,alloc,heap,std; LIBS=(); for c in ${CRATES//,/ }; do LIBS+=("$c=$KIT/lib/$c.rti"); done
build() { "$KIT/rattle" build --unproved --target "$1" --crate-name "$2" --output "$3" --library-crates $CRATES "${LIBS[@]}" "$2=$4,core,std" > "$OUT/src/$2.$1.log" 2>&1; }
export -f build 2>/dev/null
one() {
  f="$1"; rel="${f#"$HERE"/tests/}"; name="$(echo "${rel%.rt}" | sed 's#/src/main$##' | tr '/.-' '___')"
  dir="$(dirname "$f")"; copy="$OUT/src/$name"; mkdir -p "$copy"; cp -r "$dir"/. "$copy"/ 2>/dev/null
  main="$copy/$(basename "$f")"
  # Every program states its targets; these state none, which means Linux alone.
  grep -q '^#!\[targets' "$main" || awk 'BEGIN{d=0} !d && /^#!\[|^use |^fn |^pub |^mod |^#\[|^const |^struct |^impl /{print "#![targets(\"x86_64-linux\", \"x86_64-windows\")]"; d=1} {print}' "$main" > "$main.new" && mv "$main.new" "$main" 2>/dev/null
  echo "$main" > "$OUT/src/$name.main"
  build x86_64-linux "$name" "$OUT/linux/$name" "$main" || { echo "SKIP $name: not a program for std alone"; rm -f "$OUT/linux/$name"; return; }
  if ! build x86_64-windows "$name" "$OUT/win/$name.exe" "$main"; then echo "NOBUILD $name $(head -c 300 "$OUT/src/$name.x86_64-windows.log" | tr '\n' ' ')"; return; fi
  mkdir -p "$OUT/run/$name"; ( cd "$OUT/run/$name" && timeout 60 "$OUT/linux/$name" < /dev/null > "$OUT/win/$name.want" 2> "$OUT/win/$name.want-err"; echo $? > "$OUT/win/$name.code" )
  echo "BUILT $name $(cat "$OUT/win/$name.code")"
}
export -f one build; export HERE KIT OUT CRATES
find "$HERE"/tests/library "$HERE"/tests/first_programs "$HERE"/tests/language "$HERE"/tests/panic "$HERE"/tests/dialect -name '*.rt' 2>/dev/null | sort | while read -r f; do
  grep -qE '^(pub )?fn main' "$f" && one "$f"
done | tee "$OUT/build.txt"
echo "programs: $(grep -c ^BUILT "$OUT/build.txt"), not for Windows: $(grep -c ^NOBUILD "$OUT/build.txt"), skipped: $(grep -c ^SKIP "$OUT/build.txt")"
