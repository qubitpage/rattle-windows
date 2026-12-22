#!/bin/bash
# Makes src/blobs.rt from entry.S and emu.c, and src/imports.rt from system.h. Needs aarch64-linux-gnu-gcc and its binutils.
# macOS and Linux call C functions alike on ARM64, except for `...` (see system.h), so this compiler will do.
set -e
cd "$(dirname "$0")"
A=aarch64-linux-gnu; W=$(mktemp -d)
$A-gcc -c -O2 -std=gnu11 -ffreestanding -fno-builtin -nostdlib -fPIC -ffunction-sections -fdata-sections -fno-jump-tables -fno-stack-protector -fno-tree-loop-distribute-patterns \
  -fno-asynchronous-unwind-tables -mgeneral-regs-only -mno-outline-atomics -ffixed-x18 -mcmodel=tiny -Wall -Werror -Wframe-larger-than=80000 -o $W/emu.o emu.c
make() { # NAME ENTRY: the machine code that starts at ENTRY, and only what it needs. The code that `follows` comes after it.
  printf 'SECTIONS { . = 0; .text : { KEEP(*(.text.%s)) *(.text .text.* .rodata .rodata.*) . = ALIGN(4); follows = .; } /DISCARD/ : { *(.comment .note* .eh_frame*) } }' $2 > $W/$2.ld
  $A-ld --gc-sections -T $W/$2.ld -e $2 -o $W/$1 $W/entry.o $W/emu.o
  [ -z "$($A-objdump -h $W/$1 | grep -E ' \.(data|bss|got)')" ] || { echo "it has data"; exit 1; }
  $A-objcopy -O binary -j .text $W/$1 $W/$1.bin
}
$A-gcc -c -o $W/entry.o entry.S
make system_call entry; make first first; make library library
python3 - $W <<'PY'
import re,sys
w=sys.argv[1]; out="// Copyright 2026 Qubitpage\n// SPDX-License-Identifier: Apache-2.0\n\n//! The machine code of `asm/entry.S` and `asm/emu.c`, by `asm/build.sh`.\n"
for name,doc in (("system_call","What a system call goes to."),("first","What `main` does before the Linux start, which follows it."),("library","The same for a library's `rattle_main`.")):
    b=open(f"{w}/{name}.bin","rb").read(); b+=bytes(-len(b)%4)
    lines=[", ".join(f"0x{x:02x}" for x in b[i:i+16]) for i in range(0,len(b),16)]
    out+=f"\n/// {doc}\npub fn {name}() -> Vec<u8> {{\n    vec![\n        "+",\n        ".join(lines)+",\n    ]\n}\n"
    print(name,len(b),"bytes")
open("../src/blobs.rt","w").write(out)
rows=re.findall(r"^    ([XW])\((\w+),",open("system.h").read(),re.M)
out="// Copyright 2026 Qubitpage\n// SPDX-License-Identifier: Apache-2.0\n\n//! The system's functions that the runtime calls, in the order of its table (`asm/system.h`), and whether each may be missing\n//! on an older system. `asm/build.sh` makes this.\n\npub const IMPORTS: &[(&str, bool)] = &[\n"
out+="".join(f'    ("_{n}", {"true" if k=="W" else "false"}),\n' for k,n in rows)+"];\n"
open("../src/imports.rt","w").write(out); print(len(rows),"imports")
PY
[ -z "$KEEP" ] || cp $W/{system_call,first,library} $KEEP
rm -rf $W
