import sys
def arr(name, path):
    b=open(path,"rb").read()
    lines=[", ".join(f"0x{x:02x}" for x in b[i:i+16]) for i in range(0,len(b),16)]
    return f"pub fn {name}() -> Vec<u8> {{\n    vec![\n        " + ",\n        ".join(lines) + ",\n    ]\n}\n"
blob = '''// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! Machine code assembled from `winrt/prestart.S` and `winrt/dispatch.S` (GNU as, Intel syntax). Each
//! expects in `rcx` the address of the runtime's cell, which the import address table follows; the
//! Rattle code puts it there first. Regenerate with `winrt/build.sh` after changing the assembly or
//! the import list.

/// The start before Linux's start code: sets up the Windows stack for system calls, the main stack
/// and Linux's view of the arguments and environment, then falls through.
''' + arr("prestart","prestart.bin") + '''
/// Emulates the Linux system calls in `rax`, with Linux's registers.
''' + arr("system_call","dispatch.bin")
open(sys.argv[1],"w").write(blob)
