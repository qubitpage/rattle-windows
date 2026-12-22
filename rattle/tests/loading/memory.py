#!/usr/bin/env python3
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""memory.py PROGRAM OUT [ARGUMENTS]: runs a program on Linux, x86-64 or ARM64, and writes what is in its memory before its first instruction to OUT.before,
and after it has filled in its pointers to OUT.after. `loaded.py PROGRAM` has to have written PROGRAM.plan. It needs only Python."""
import ctypes, json, os, platform, signal, sys
libc = ctypes.CDLL(None, use_errno=True); libc.ptrace.argtypes = [ctypes.c_long, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p]; libc.ptrace.restype = ctypes.c_long
TRACEME, CONT, KILL = 0, 7, 8; program, out = os.path.realpath(sys.argv[1]), sys.argv[2]; plan = json.load(open(program + ".plan")); is_arm = platform.machine() == "aarch64"
pid = os.fork()
if pid == 0: libc.ptrace(TRACEME, 0, None, None); os.execv(program, [program] + sys.argv[3:])
def stopped(what):
    _, status = os.waitpid(pid, 0)
    if not os.WIFSTOPPED(status) or os.WSTOPSIG(status) != what: sys.exit(f"it did not stop there: {status:#x}")
stopped(signal.SIGTRAP); maps = [l.split() for l in open(f"/proc/{pid}/maps")]; base = min(int(l[0].split("-")[0], 16) for l in maps if l[-1] == program)
def save(name):
    mem = open(f"/proc/{pid}/mem", "rb"); data = bytearray(plan["image"]); rights = [""] * (plan["image"] // 4096)
    for l in open(f"/proc/{pid}/maps"):
        a, b = (int(x, 16) for x in l.split()[0].split("-")); p = l.split()[1]
        for at in range(max(a, base), min(b, base + len(data)), 4096): mem.seek(at); data[at - base:at - base + 4096] = mem.read(4096); rights[(at - base) // 4096] = p[:3].replace("-", "")
    open(f"{out}.{name}", "wb").write(data); json.dump({"base": base, "rights": rights}, open(f"{out}.{name}.json", "w"))
save("before"); trap = bytes.fromhex("000020d4") if is_arm else b"\xcc"; at = base + plan["after"]
with open(f"/proc/{pid}/mem", "r+b", 0) as mem:
    mem.seek(at); old = mem.read(len(trap)); mem.seek(at); mem.write(trap); libc.ptrace(CONT, pid, None, None); stopped(signal.SIGTRAP); mem.seek(at); mem.write(old)
save("after"); libc.ptrace(KILL, pid, None, None); print(f"{program}: at {base:#x} on {platform.machine()}, Linux {platform.release()}")
