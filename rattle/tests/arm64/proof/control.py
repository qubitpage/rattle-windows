# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""control.py X86 ARM64 [COUNT] [SECONDS]: turns one bit in the translated code of each of COUNT pieces and counts what prove.py says of
them. A prover that says PROVED to anything would show here. Some turned bits do no harm (a register that nothing reads, a shift by
the same amount said otherwise), so the few that are still PROVED are printed, to be read by hand."""
import collections, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prove, z3
R = random.Random(5)
xs, translated = prove.read(sys.argv[1]), prove.read(sys.argv[2])
count = int(sys.argv[3]) if len(sys.argv) > 3 else 150
seconds = int(sys.argv[4]) if len(sys.argv) > 4 else 5
found, still = collections.Counter(), []
# What `quotient` and `signed_quotient` of prove.py say of 32 and 64 bits, for all numbers of up to 10 and 20.
for h in (4, 7, 10):
    a, b = z3.BitVecs("a b", h); s = z3.Solver(); least, wide = z3.BitVecVal(1 << h - 1, h), lambda v: z3.SignExt(h, v)
    s.add(b != 0, z3.Or(z3.UDiv(z3.ZeroExt(h, a), z3.ZeroExt(h, b)) != z3.ZeroExt(h, z3.UDiv(a, b)), wide(a) / wide(b) != z3.If(z3.And(a == least, b == -1), z3.ZeroExt(h, least), wide(a / b))))
    assert s.check() == z3.unsat, h
pieces = [k for k in range(len(xs)) if xs[k][0][0] == "0"]
R.shuffle(pieces)
for k in pieces[:count]:
    (name, x), code = xs[k], bytearray(translated[k][1])
    at = R.randrange(0, max(4, len(code) - 8))
    code[at] ^= 1 << R.randrange(8)
    try: answer = prove.prove(name[1:], name[0], x, bytes(code), seconds)[0]
    except Exception: answer = "UNKNOWN"
    found[answer] += 1
    if answer == "PROVED": still.append((name, x.hex(), translated[k][1].hex(), at, code[at & ~3:(at & ~3) + 4].hex()))
print(dict(found))
print(*still, sep="\n")
