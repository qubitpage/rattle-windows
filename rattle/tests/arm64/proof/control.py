# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""control.py X86 ARM64 [COUNT] [SECONDS]: turns one bit in the translated code of each of COUNT pieces and counts what prove.py says of
them. A prover that says PROVED to anything would show here. Some turned bits do no harm (a register that nothing reads, a shift by
the same amount said otherwise), so the few that are still PROVED are printed, to be read by hand."""
import collections, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prove
R = random.Random(5)
xs, translated = prove.read(sys.argv[1]), prove.read(sys.argv[2])
count = int(sys.argv[3]) if len(sys.argv) > 3 else 150
seconds = int(sys.argv[4]) if len(sys.argv) > 4 else 5
found, still = collections.Counter(), []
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
