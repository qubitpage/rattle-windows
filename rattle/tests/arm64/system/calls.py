#!/usr/bin/env python3
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""calls.py: compares the table of system calls in compiler/backend/arm64/asm/emu.c, and each other number there, with Linux's own headers for both
processors: each pair has to be the same call by name. It needs a cross compiler's headers (gcc-aarch64-linux-gnu)."""
import os, re, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__)); code = open(f"{here}/../../../compiler/backend/arm64/asm/emu.c").read()
def numbers(cc):
    out = subprocess.run([cc, "-E", "-dM", "-include", "asm/unistd.h", "-"], input="", capture_output=True, text=True, check=True).stdout; of = dict(re.findall(r"#define (__NR\w+) (\S+)", out)); got = {}
    for n, v in of.items():
        while v in of: v = of[v]
        if v.isdigit() and n.startswith("__NR_"): got[n[5:]] = int(v)
    return got
x, a = numbers("gcc"), numbers("aarch64-linux-gnu-gcc"); names = {v: n for n, v in x.items()}; there = {v: n for n, v in a.items()}; wrong = []
pairs = [(int(p), int(q)) for p, q in re.findall(r"\{(\d+), (\d+)\}", code.split("SAME[][2] = {")[1].split("};")[0])]
for p, q in pairs:
    if names.get(p) != there.get(q) and {names.get(p), there.get(q)} not in ({"newfstatat", "fstatat"}, {"umount2", "umount"}): wrong.append(f"{p} is {names.get(p)}, and {q} is {there.get(q)}")
if len({p for p, _ in pairs}) != len(pairs): wrong.append("a call is there twice")
# Each case names its call, and the call that does the same on ARM64.
MEANS = {"open": "openat", "creat": "openat", "openat": "openat", "stat": "newfstatat", "lstat": "newfstatat", "fstat": "fstat", "newfstatat": "newfstatat", "poll": "ppoll", "access": "faccessat", "pipe": "pipe2", "dup2": "dup3", "fork": "clone",
    "fcntl": "fcntl", "rename": "renameat", "mkdir": "mkdirat", "rmdir": "unlinkat", "link": "linkat", "unlink": "unlinkat", "symlink": "symlinkat", "readlink": "readlinkat", "chmod": "fchmodat", "chown": "fchownat", "lchown": "fchownat", "getpgrp": "getpgid",
    "epoll_create": "epoll_create1", "epoll_wait": "epoll_pwait", "epoll_pwait": "epoll_pwait", "epoll_ctl": "epoll_ctl", "eventfd": "eventfd2", "preadv2": "preadv2", "pwritev2": "pwritev2"}
body = code.split("i64 emulate(")[1]; cases = 0
for line in body.splitlines():
    found = [int(n) for n in re.findall(r"case (\d+):", line)]
    for n in found:
        want = MEANS.get(names.get(n)); cases += 1
        if want is None: wrong.append(f"case {n}, {names.get(n)}, isn't known"); continue
        if n in (232, 281): got = [22]
        elif n in (327, 328): got = [a["preadv2"] if n == 327 else a["pwritev2"]]; wrong += [] if f"{a['preadv2']} : {a['pwritev2']}" in body and f"{a['readv']} : {a['writev']}" in body else ["preadv2 and pwritev2"]
        else: rest = body[body.index(f"case {n}:"):]; got = [int(m) for m in re.findall(r"(?:C|call6)\((\d+),", rest)[:1]]
        if [there.get(g) for g in got] not in ([want], [{"newfstatat": "fstatat"}.get(want)]): wrong.append(f"case {n}, {names[n]}, makes {[there.get(g) for g in got]}")
for n, name in re.findall(r"C\((\d+), [^;]*;?.*?/\* (uname|memfd_create)", code):
    if there[int(n)] != name: wrong.append(f"{n} is {there[int(n)]}, and not {name}")
if any(x[n] != a[n] for n in set(x) & set(a) if x[n] >= 424): wrong.append("numbers from 424 on differ")
missing = sorted(n for v, n in names.items() if v < 424 and v not in {p for p, _ in pairs} and n not in MEANS and n in a)
print(f"{len(pairs)} pairs and {cases} cases: {len(wrong)} wrong"); [print(" ", w) for w in wrong]; print("calls that both processors have and that fail with ENOSYS here:", " ".join(missing)); sys.exit(bool(wrong))
