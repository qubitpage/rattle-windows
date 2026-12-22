#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Writes the machine code of arm64.S and windows.S into the two crates that use it. It needs GNU binutils for both.
set -e; cd "$(dirname "$0")"; W=$(mktemp -d)
write() { # OUT NAME... , from $W/o.bin and $W/labels
  local out=$1; shift
  { printf '// Copyright 2026 Qubitpage\n// SPDX-License-Identifier: Apache-2.0\n\n//! The machine code of `%s`, by `asm/build.sh`.\n' "$source"
    for name in "$@"; do python3 - "$W/o.bin" "$W/labels" "$name" <<'P'
import sys
code = open(sys.argv[1], "rb").read(); at = {l.split()[2]: int(l.split()[0], 16) for l in open(sys.argv[2])}; n = sys.argv[3]
part = code[at[n]:at[n + "_end"]]
print(f"\npub const {n.upper()}: &[u8] = &[")
for k in range(0, len(part), 16): print("    " + " ".join(f"0x{b:02x}," for b in part[k:k + 16]))
print("];")
P
    done; } > "$out"; }
aarch64-linux-gnu-as -o $W/o.o arm64.S; [ -z "$(aarch64-linux-gnu-objdump -r $W/o.o | grep R_AARCH64)" ]
aarch64-linux-gnu-objcopy -O binary -j .text $W/o.o $W/o.bin; aarch64-linux-gnu-nm $W/o.o > $W/labels
source=arm64.S write ../hosted/src/arm64_code.rt call_foreign call_libc settle from_foreign from_libc
as --64 -o $W/o.o windows.S; [ -z "$(objdump -r $W/o.o | grep R_X86)" ]
objcopy -O binary -j .text $W/o.o $W/o.bin; nm $W/o.o > $W/labels
source=windows.S write ../targets/src/windows_code.rt call_foreign from_foreign
