#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Builds the programs that tests/windows/conformance.sh has collected for ARM64 too, from the same sources, and puts what
# x86-64 Linux printed beside them. run.sh then runs them on an ARM64 computer or a phone.
#   conformance.sh KIT FOLDER OUT        FOLDER: where the other script put its results
set -u
KIT="$(realpath "$1")"; FROM="$(realpath "$2")"; mkdir -p "$3"; OUT="$(realpath "$3")"; rm -rf "$OUT/bin" "$OUT/log"; mkdir "$OUT/bin" "$OUT/log"
one() {
  if TARGET=aarch64-linux "$KIT/build.sh" "$(cat "$FROM/src/$1.main")" "$OUT/bin/$1" > "$OUT/log/$1" 2>&1; then
    cp "$FROM/win/$1.want" "$FROM/win/$1.want-err" "$FROM/win/$1.code" "$OUT/bin/"; echo "BUILT $1"
  else echo "NOBUILD $1 $(grep -m1 error "$OUT/log/$1")"; fi
}
export -f one; export KIT FROM OUT
grep '^BUILT' "$FROM/build.txt" | cut -d' ' -f2 | xargs -P "$(nproc)" -I{} bash -c 'one {}' | tee "$OUT/build.txt" | grep -v '^BUILT'
echo "programs: $(grep -c '^BUILT' "$OUT/build.txt"), not for ARM64: $(grep -c '^NOBUILD' "$OUT/build.txt")"
