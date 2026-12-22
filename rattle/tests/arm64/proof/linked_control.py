# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""linked_control.py X86 ARM64 PLACES CACHE CUTS COUNT [PROCESSES]: whether linked.py finds a mistake. After `CUTS=CUTS linked.py X86 ARM64 PLACES 4 CACHE` has proved a program, this changes one bit of its
ARM64 code at a time, anywhere, and proves the piece with that bit again: how many of the changes are no longer proved. Those that are should be harmless, and are printed."""
import collections, multiprocessing, os, pickle, random, sys
import linked
from linked import File, Function, Piece, Unknown, hints, items
def load(x, a, tool):
    linked.IS_WHOLE = x.endswith(".whole")
    program, arm = File(x), File(a); there, _ = items(program, arm); linked.THERE = there; out = []
    for name, (at, size) in program.functions.items():
        if linked.is_runtime(name[0]) and (not linked.IS_WHOLE or name[0] in linked.ANOTHER): continue
        b, n = arm.functions[name]; before = 4 * (name[0] == "_start"); b += before; n -= before; out.append(Function(name, at, b, program.bytes(at, at + size), arm.bytes(b, b + n)))
    hints(out, tool); return out
def one(job):
    k, at, bit = job; f = FUNCTIONS[k]; good = f.arm; w = int.from_bytes(good[at:at + 4], "little") ^ 1 << bit; f.arm = good[:at] + w.to_bytes(4, "little") + good[at + 4:]
    try:
        for c in sorted(f.cuts):
            if c not in f.insts: continue
            p = Piece(f, c, linked.THERE, None)
            if not any(a <= at < b for a, b in p.ranges): continue
            widths, short = CUTS[f.name, c]
            if short is None: return job, "outside", ""
            before = CACHE[short][0]
            try: p.key(widths); out, why = p.prove(widths, 10)
            except Unknown as e: return job, "undecided", str(e)
            except Exception as e: return job, "undecided", f"{type(e).__name__} {e}"[:100]
            if out is None: return job, "found", why
            if out != before: return job, "found", "fewer bits of a vector register, or another way"
            for k in p.inside:
                why = linked.barriers(f, k, f.places[k], f.places[f.after[k]] if f.after[k] in f.places_at else f.code_end)
                if why: return job, "found", why
            i = f.insts[c]; return job, "proved", f"{f.name[0]} at {c}: {i.mnemonic} {i.op_str} | {int.from_bytes(good[at:at + 4], 'little'):08x} -> {w:08x}"
        return job, "outside", ""
    finally: f.arm = good
if __name__ == "__main__":
    sys.setrecursionlimit(20000); FUNCTIONS = load(*sys.argv[1:4]); CACHE = pickle.load(open(sys.argv[4], "rb")); CUTS = pickle.load(open(sys.argv[5], "rb")); random.seed(7); jobs = []
    for f in FUNCTIONS: f.is_lent = any(linked.lends(i) for i in f.insts.values())
    words = [(k, at) for k, f in enumerate(FUNCTIONS) for at in range(0, f.code_end, 4)]
    for _ in range(int(sys.argv[6])): k, at = random.choice(words); jobs.append((k, at, random.randrange(32)))
    with multiprocessing.get_context("fork").Pool(int(sys.argv[7]) if len(sys.argv) > 7 else None) as pool: all_ = pool.map(one, jobs, 2)
    print(f"{len(all_)} changes of one bit:", dict(collections.Counter(r for _, r, _ in all_)))
    for _, r, why in all_:
        if r == "proved": print("  still proved:", why)
