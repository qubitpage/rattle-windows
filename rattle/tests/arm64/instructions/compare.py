# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""compare.py CASES X86-RESULTS ARM64-RESULTS [STATES]"""
import collections, struct, sys
cases = open(sys.argv[1], "rb").read(); a = open(sys.argv[2], "rb").read(); b = open(sys.argv[3], "rb").read(); states = int(sys.argv[4]) if len(sys.argv) > 4 else 64
n = struct.unpack_from("<I", cases)[0]; at = 4; names = []; codes = []
for _ in range(n):
    s = struct.unpack_from("<I", cases, at)[0]; codes.append(cases[at + 4:at + 4 + s]); at += 4 + s
    s = struct.unpack_from("<I", cases, at)[0]; names.append(cases[at + 4:at + 4 + s].decode()); at += 4 + s
SIZE = 49 * 8; assert len(a) == len(b) == n * states * SIZE, (len(a), len(b), n * states * SIZE)
R = "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15".split() + [f"xmm{k // 2}.{k % 2}" for k in range(32)] + ["memory"]
bad = collections.Counter()
for c in range(n):
    for s in range(states):
        o = (c * states + s) * SIZE
        if a[o:o + SIZE] == b[o:o + SIZE]: continue
        x, y = struct.unpack_from("<49Q", a, o), struct.unpack_from("<49Q", b, o); bad[names[c]] += 1
        if bad[names[c]] < 3: print(names[c], codes[c].hex(), "state", s, *[f"{R[k]}: x86 {x[k]:x} arm64 {y[k]:x}" for k in range(49) if x[k] != y[k]][:4])
print(f"{n} runs of code, {len(set(names))} kinds, {n * states} comparisons: {sum(bad.values())} differ")
for k, v in bad.most_common(40): print(f"  {k}: {v}")
sys.exit(bool(bad))
