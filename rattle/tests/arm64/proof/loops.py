# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""loops.py X86 ARM64 [REGISTERS]: proves the division of 128 bits by 64, which ARM64 has no instruction for.

The translator writes a loop of 64 rounds, too long for prove.py. Here Z3 proves, on the very bytes that it wrote:
1. what comes before the loop makes the invariant true, or takes the short way, which is one `udiv`;
2. a round of the loop keeps the invariant, for every number of rounds that are left;
3. after the last round, the invariant gives a quotient Q and a rest R with N = Q * d + R and R < d;
4. only one Q and R are so, for whole numbers of any size. x86-64's `div` gives those by its definition.

The invariant after i rounds: the upper 64 + i bits of N are P + R, with R < d, where P is Q * d and Q has i bits. P is kept beside
Q in each round (2 * P, and d more where Q's new bit is 1), which the lemma `product` allows. x86-64 stops where the quotient
needs more than 64 bits, that is unless the upper half of N is less than d, so that is given."""
import sys, z3, prove
from z3 import BitVec, BitVecVal as V, Extract, Concat, ZeroExt, LShR, If, And, Not, Implies, ULT
def valid(what, claim, given=(), seconds=120):
    import time; began = time.time(); s = z3.Solver(); s.set("timeout", 3000); s.add(*given); s.add(Not(claim)); r = s.check()
    if "-v" in sys.argv: print(what, r, f"{time.time() - began:.1f}", flush=True)
    if r != z3.unsat: r = prove.second(s, seconds)
    if r not in (z3.unsat, "unsat"): raise SystemExit(f"NOT PROVED: {what}: {r}")
def lemmas():
    q, r, a, b, d = z3.Ints("q r a b d")
    s = z3.Solver(); s.add(d > 0, 0 <= r, r < d, 0 <= b, b < d, q * d + r == a * d + b)
    # If they differed, by t, the rests would differ by t * d, which is at least d.
    t = z3.Int("t"); s.add(q == a + t); s.push(); s.add(t >= 1); assert s.check() == z3.unsat; s.pop(); s.add(t <= -1); assert s.check() == z3.unsat
    s = z3.Solver(); x = z3.Int("x"); s.add(z3.Or(x == 0, x == 1), (2 * q + x) * d != 2 * (q * d) + If(x == 1, d, 0)); assert s.check() == z3.unsat
def case(arm, at):
    """`arm` has `Emitter::divide`'s 23 instructions at this place. They are proved for whatever is in the registers and in memory."""
    again, end = at + 4 * 7, at + 4 * 17; loop, after, out = (prove.BASE + k for k in (again, end, at + 4 * 21))
    k = int.from_bytes(arm[again + 16:again + 20], "little") >> 16 & 31; assert k not in range(12, 18), "the divisor's register"
    reg = lambda s, k: s.get(prove.AO[k], 64); low, high = prove.R0[0], prove.R0[2]; N = Concat(high, low)
    prove.STOP = {loop, out}; ways = run_from(arm, at, prove.begin(prove.A)); d = reg(prove.begin(prove.A), k)
    inside = [s for pc, s in ways if pc == loop]; short = [s for pc, s in ways if pc == out]; assert len(inside) == len(short) == 1; start = inside[0]
    if "-v" in sys.argv: print(k, start.c, "|", short[0].c)
    given = [ULT(high, d)]; valid("one of the two ways", z3.Or(start.c, short[0].c), given)
    valid("the loop's start", And(reg(start, 15) == high, reg(start, 14) == low, reg(start, 13) == 64), [start.c] + given)
    q = z3.UDiv(low, d); valid("the short way", And(high == 0, reg(short[0], 0) == q, reg(short[0], 2) == low - q * d), [short[0].c] + given)
    # A round with each number of rounds left, from any state that keeps the invariant.
    R, L = z3.BitVecs("R L", 64); P = BitVec("P", 129); D = d; s = prove.begin(prove.A); s.put(prove.AO[15], R); s.put(prove.AO[14], L); big = lambda v: ZeroExt(129 - v.size(), v)
    def holds(R, L, left, P):
        """L has the bits of N that are still to come, above Q's."""
        top = LShR(big(N), left); to_come = [Extract(63, 64 - left, L) == Extract(left - 1, 0, low)] if left else []
        return And(ULT(R, D), top == P + big(R), z3.ULE(P, top), *to_come)
    quotient = lambda L, left: ZeroExt(left, Extract(63 - left, 0, L)) if left < 64 else V(0, 64)
    valid("the invariant at the start", holds(high, low, 64, V(0, 129)), given)
    for left in range(64, 0, -1):
        s2 = s.copy(); s2.put(prove.AO[13], V(left, 64)); before = [holds(R, L, left, P)]; prove.STOP = {loop, after}; rounds = run_from(arm, again, s2); total = z3.BoolVal(False)
        for pc, o in rounds:
            assert pc == (after if left == 1 else loop) and z3.eq(z3.simplify(reg(o, 13)), V(left - 1, 64)), "the count"
            R2, L2 = reg(o, 15), reg(o, 14); new = Extract(0, 0, L2) == 1; P2 = 2 * P + If(new, big(D), V(0, 129)); total = z3.Or(total, o.c)
            valid(f"a round with {left} left", And(holds(R2, L2, left - 1, P2), quotient(L2, left - 1) == 2 * quotient(L, left) + If(new, V(1, 64), V(0, 64))), before + [o.c])
            for r in range(29):
                if r not in (12, 13, 14, 15): assert z3.eq(z3.simplify(reg(o, r)), z3.simplify(reg(s, r))), f"x{r} stays"
            assert z3.eq(o.m, s.m) and z3.eq(o.stack, s.stack), "memory stays"
        valid("some way is taken", total, before)
    # After the loop: Q in x14 and R in x15 go to rax and rdx.
    prove.STOP = {out}; s = start.copy(); s.c = z3.BoolVal(True); s.put(prove.AO[15], R); s.put(prove.AO[14], L)
    for pc, o in run_from(arm, end, s):
        valid("the end", And(reg(o, 0) == L, reg(o, 2) == R), [o.c])
        for r in range(29):
            if r not in (0, 2, *range(12, 18)): assert z3.eq(z3.simplify(reg(o, r)), z3.simplify(reg(start, r))) and z3.eq(z3.simplify(reg(short[0], r)), z3.simplify(reg(start, r))), f"x{r} stays"
def bits(code, is_deposit):
    """`pext` or `pdep`, for each place of the mask in turn. Before place k, the mask in x17 has lost its lower places, and x15 is what
    `prove.place` has made of them. Where the mask has a 0, the code does nothing, and the loop's next round is for the next 1."""
    reg = lambda s, k: s.get(prove.AO[k], 64); loop, out = prove.BASE + 8, prove.BASE + len(code); prove.STOP = {loop}; S, M, r, at = z3.BitVecs("S M r at", 64)
    first = prove.begin(prove.A); first.put(prove.AO[16], S); first.put(prove.AO[17], M); (_, o), = run_from(code, 0, first)
    one = V(1, 64); mask = lambda k: M & ~((1 << k) - 1) if k < 64 else V(0, 64)
    def holds(o, k, r, at): return And(reg(o, 17) == mask(k), reg(o, 15) == r, z3.ULE(at, k), *([reg(o, 16) == LShR(S, at)] if is_deposit else [reg(o, 16) == S, reg(o, 13) == one << at]))
    valid("the start", holds(o, 0, V(0, 64), V(0, 64)))
    for k in range(64):
        r2, at2 = prove.place(is_deposit, k, S, M, r, at); s = prove.begin(prove.A)
        for n in (13, 15, 16, 17): s.put(prove.AO[n], z3.BitVec(f"now{n}", 64))
        before = [holds(s, k, r, at)]; is_set = Extract(k, k, M) == 1; valid(f"a 0 at {k}", holds(s, k + 1, r2, at2), before + [Not(is_set)])
        prove.STOP = {loop, out}; rounds = run_from(code, 8, s.copy()); total = z3.BoolVal(False)
        for pc, o in rounds:
            total = z3.Or(total, o.c)
            if pc == out: valid(f"no end at {k}", reg(s, 17) == 0, [o.c]); continue
            valid(f"a 1 at {k}", holds(o, k + 1, r2, at2), before + [o.c, is_set])
            for n in range(29):
                if n not in range(12, 18): assert z3.eq(z3.simplify(reg(o, n)), z3.simplify(reg(s, n))), f"x{n} stays"
            assert z3.eq(o.m, s.m) and z3.eq(o.stack, s.stack), "memory stays"
        valid("some way is taken", total)
    s = prove.begin(prove.A); s.put(prove.AO[17], V(0, 64)); (pc, o), = run_from(code, 8, s); assert pc == out and z3.eq(reg(o, 15), reg(s, 15)), "the end"
def run_from(code, at, s): prove.WAYS = []; prove.run(prove.A, code, s, 60, at); return prove.WAYS
if __name__ == "__main__":
    lemmas(); prove.IS_WHOLE = False; seen = set()
    for name, arm in prove.read(sys.argv[2]):
        for at in prove.places(arm):
            if arm[at:at + 84] not in seen and (len(sys.argv) < 4 or str(int.from_bytes(arm[at + 44:at + 48], "little") >> 16 & 31) in sys.argv[3].split(",")): seen.add(arm[at:at + 84]); case(arm, at); print("PROVED the division by", f"x{int.from_bytes(arm[at + 44:at + 48], 'little') >> 16 & 31}", flush=True)
    for code, is_deposit in ((prove.EXTRACT, False), (prove.DEPOSIT, True)):
        if len(sys.argv) < 4 or "bits" in sys.argv[3]: bits(code, is_deposit); print("PROVED", "pdep" if is_deposit else "pext", flush=True)
    print(len(seen), "different codes")
