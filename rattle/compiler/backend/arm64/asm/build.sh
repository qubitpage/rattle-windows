#!/bin/bash
# Makes src/blob.rt from entry.S and emu.c. Needs aarch64-linux-gnu-gcc and its binutils.
set -e
cd "$(dirname "$0")"
A=aarch64-linux-gnu; W=$(mktemp -d)
$A-gcc -c -O2 -std=gnu11 -ffreestanding -fno-builtin -nostdlib -fPIC -fno-jump-tables -fno-stack-protector -fno-tree-loop-distribute-patterns \
  -fno-asynchronous-unwind-tables -mgeneral-regs-only -mno-outline-atomics -ffixed-x18 -mcmodel=tiny -Wall -Werror -o $W/emu.o emu.c
$A-gcc -c -o $W/entry.o entry.S
printf 'SECTIONS { . = 0; .text : { */entry.o(.text) *(.text .text.* .rodata .rodata.*) } /DISCARD/ : { *(.comment .note* .eh_frame*) } }' > $W/l.ld
$A-ld -T $W/l.ld -e entry -o $W/all $W/entry.o $W/emu.o
[ -z "$($A-objdump -h $W/all | grep -E ' \.(data|bss|got)')" ] || { echo "it has data"; exit 1; }
$A-objcopy -O binary -j .text $W/all $W/all.bin
python3 - $W/all.bin <<'PY'
import sys
b=open(sys.argv[1],"rb").read(); b+=bytes(-len(b)%4)
lines=[", ".join(f"0x{x:02x}" for x in b[i:i+16]) for i in range(0,len(b),16)]
open("../src/blob.rt","w").write("// Copyright 2026 Qubitpage\n// SPDX-License-Identifier: Apache-2.0\n\n//! The machine code of `asm/entry.S` and `asm/emu.c`, by `asm/build.sh`.\n\npub fn system_call() -> Vec<u8> {\n    vec![\n        "+",\n        ".join(lines)+",\n    ]\n}\n")
print(len(b),"bytes")
PY
rm -rf $W
