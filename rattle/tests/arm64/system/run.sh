#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
# Checks ARM64's hand-written system layer: the numbers of the calls, what emulate.c says of the C code, and the registers that the assembly keeps. Needs cbmc, gcc,
# gcc-aarch64-linux-gnu, and Python with pyvex and z3.
cd "$(dirname "$0")"; W=$(mktemp -d); E=../../../compiler/backend/arm64/asm/emu.c; A=/usr/aarch64-linux-gnu/include; X=/usr/include/x86_64-linux-gnu; bad=0
python3 calls.py | head -5 | cut -c1-200; [ ${PIPESTATUS[0]} = 0 ] || bad=1
python3 - $E > $W/emu_without_call.c <<'P'
import re, sys
t = open(sys.argv[1]).read(); a = t.index("static inline i64 call6("); b = t.index("#define C(", a); sys.stdout.write(t[:a] + t[b:])
P
flag() { printf '#include <asm/fcntl.h>\nVALUE O_%s\n' $2 | $1 -E -P - | awk '/^VALUE/{print $2}'; }
D="-DX86_STAT=\"$X/asm/stat.h\" -DARM_STAT=\"$A/asm-generic/stat.h\""; for f in DIRECTORY NOFOLLOW DIRECT LARGEFILE; do D="$D -DX86_$f=$(flag gcc $f) -DARM_$f=$(flag aarch64-linux-gnu-gcc $f)"; done; echo "$D" | tr ' ' '\n' | grep -E "_(DIR|NOF|LAR)" | tr '\n' ' '; echo
prove() { timeout 1500 cbmc --function $1 --unwind 130 --unwinding-assertions --unwindset epoll_wait.0:66 --bounds-check --pointer-check --signed-overflow-check --undefined-shift-check --div-by-zero-check --drop-unused-functions --slice-formula -DCALL=0 -I $W $D emulate.c > $W/out 2>&1; }
for f in check_stat check_flags check_events check_control check_poll; do prove $f; r=$?; echo "$f: $(grep -E '^\*\* |^VERIFICATION' $W/out | tr '\n' ' ')"; [ $r = 0 ] || { bad=1; grep -E "FAILURE|error" $W/out | head -12; }; done
one() { W2=$(mktemp -d); W=$W prove1 $1 > $W2/out 2>&1 && echo good || echo "check_all, call $1: $(grep -E 'FAILURE|error|VERIF' $W2/out | head -3)"; rm -r $W2; }
prove1() { timeout 1500 cbmc --function check_all --unwind 130 --unwinding-assertions --unwindset epoll_wait.0:66 --bounds-check --pointer-check --signed-overflow-check --undefined-shift-check --div-by-zero-check --drop-unused-functions --slice-formula -DCALL=$1 -I $W $D emulate.c; }
export -f one prove1; export W D; seq 0 480 | xargs -P $(nproc) -I{} bash -c "one {}" > $W/all; echo "check_all: $(grep -c good $W/all) of 481, for each number from 0 to 480"; grep -v good $W/all | head -20; [ $(grep -c good $W/all) = 481 ] || bad=1
[ -f registers.py ] && { python3 registers.py || bad=1; }
rm -r $W; exit $bad
