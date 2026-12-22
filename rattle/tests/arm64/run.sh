#!/bin/sh
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# run.sh FOLDER [JOBS [EMULATOR]]: runs each ARM64 program in the folder, and compares what it prints and its exit status with
# what the same program gave on x86-64 Linux. It needs only what Android's own shell has. On macOS, PANIC=101: a panic ends a
# program with that status there, and with a signal (132) on Linux.
D=$(cd "$1" && pwd); J=${2:-4}; E=$3; W=${TMPDIR:-/tmp}/rattle-run-$$; mkdir -p "$W"; ulimit -c 0
one() {
  n=$1; mkdir -p "$W/$n"; cd "$W/$n" || return
  # Android 10's `timeout` hides how a program ended, so the shell waits itself.
  $E "$D/$n" < /dev/null > "$W/$n.out" 2> "$W/$n.all" & p=$!
  (s=0; while [ $s -lt 180 ] && kill -0 $p 2> /dev/null; do sleep 1; s=$((s + 1)); done; kill -9 $p 2> /dev/null) > /dev/null 2>&1 &
  wait $p 2> /dev/null; c=$?
  # Shells and `timeout` add a line of their own for a program that a panic ended.
  grep -v -e 'monitored command dumped core' -e 'uncaught target signal' -e '^Illegal instruction *$' -e '^Trace/breakpoint trap *$' "$W/$n.all" > "$W/$n.err"
  w=$(cat "$D/$n.code"); [ "$w" = 132 ] && w=${PANIC:-132}; grep -v 'monitored command dumped core' "$D/$n.want-err" > "$W/$n.werr"
  if [ "$c" = "$w" ] && cmp -s "$W/$n.out" "$D/$n.want" && cmp -s "$W/$n.err" "$W/$n.werr"; then echo "SAME $n"; else
    echo "DIFFERS $n status $c not $w"; diff "$W/$n.out" "$D/$n.want" | head -4 | cut -c1-160; diff "$W/$n.err" "$W/$n.werr" | head -4 | cut -c1-160; fi
}
part() { k=0; for f in "$D"/*.code; do k=$((k + 1)); [ $((k % J)) = "$1" ] || continue; b=${f##*/}; one "${b%.code}"; done > "$W/part$1" 2>&1; }
i=0; while [ $i -lt "$J" ]; do part $i & i=$((i + 1)); done; wait
cat "$W"/part* | grep -v '^SAME'; echo "same: $(cat "$W"/part* | grep -c '^SAME'), different: $(cat "$W"/part* | grep -c '^DIFFERS')"; cd /; rm -rf "$W"
