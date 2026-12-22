#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
# test.sh TRANSLATE [SEED [COUNT]]: on x86-64, with qemu-aarch64 in place of an ARM64 processor.
set -e; H=$(cd "$(dirname "$0")" && pwd); W=$(mktemp -d); python3 $H/cases.py $W/x86 ${2:-1} ${3:-40}; $1 $W/x86 $W/arm
gcc -O1 -mavx2 -o $W/run $H/run.c; aarch64-linux-gnu-gcc -O1 -static -o $W/run-arm $H/run.c
$W/run $W/x86 $W/a; qemu-aarch64 $W/run-arm $W/arm $W/b; python3 $H/compare.py $W/x86 $W/a $W/b; rm -rf $W
