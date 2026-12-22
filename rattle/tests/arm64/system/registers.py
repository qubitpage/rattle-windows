# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""registers.py: proves of the bytes in compiler/backend/arm64/src/blob.rt that the routine for system calls gives the call's number and arguments to
the C code, or to Linux for `clone`, in the right places, and comes back to its caller with every register that has a value as it was, for any registers and memory.

The C code is taken to keep x19 to x29 and sp, as its compiler promises, and to write only below its own stack pointer and where the caller's arguments lead, which is not the routine's
frame. Linux keeps all registers but x0. The models of the processor are Valgrind's; see ../proof/prove.py."""
import os, re, sys
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, f"{here}/../proof")
import prove, z3
from prove import A, AO, V, simplify
code = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})\b", open(f"{here}/../../../compiler/backend/arm64/src/blob.rt").read().split("vec![")[1])); SP = A.registers["xsp"][0]
r = [z3.BitVec(f"x{k}", 64) for k in range(31)]; sp = z3.BitVec("sp", 64); M = prove.M0; calls = []; failed = 0
def word(m, at): return prove.join([z3.Select(m, simplify(at + k)) for k in range(8)])
def fresh(n): return z3.FreshConst(z3.BitVecSort(64), n)
def instead(pc, s):
    w = int.from_bytes(code[pc - prove.BASE:][:4], "little")
    if w >> 26 == 0x25:     # bl: the C code
        at = s.get(SP, 64); calls.append(("C", s.get(AO[0], 64), [word(s.m, simplify(s.get(AO[1], 64) + 8 * k)) for k in range(6)], at, s.get(AO[1], 64))); after = z3.FreshConst(M.sort(), "after")
        for k in range(120): after = z3.Store(after, simplify(at + k), z3.Select(s.m, simplify(at + k)))     # the routine's own frame
        for k in range(8): after = z3.Store(after, simplify(r[28] + k), z3.Select(s.m, simplify(r[28] + k)))     # and where it goes back to
        s.m = after
        for k in list(range(19)) + [30]: s.put(AO[k], fresh(f"any{k}"))
        s.put(AO[0], z3.BitVec("answer", 64)); return pc + 4
    if w == 0xd4000001:     # svc
        calls.append(("Linux", s.get(AO[8], 64), [s.get(AO[k], 64) for k in range(5)], s.get(SP, 64), None)); s.put(AO[0], z3.BitVec("answer", 64)); return pc + 4
prove.IS_LINKED, prove.INSTEAD, prove.FROM_TABLE, prove.TABLE = True, instead, lambda at, size: None, lambda s, to: None
class Stop:
    def __contains__(_, pc): return False
prove.STOP = Stop(); s = prove.State(prove.collections.defaultdict(lambda: V(0, 256)), M, z3.BoolVal(True))
for k in range(31): s.put(AO[k], r[k])
s.put(SP, sp); s.put(A.registers["cc_op"][0], V(0, 64)); ends = prove.run(A, code, s, 200)
def claim(what, holds, given):
    global failed
    ok = True
    for part in holds.children() if z3.is_and(holds) else [holds]:
        if z3.is_true(simplify(part)): continue
        solver = z3.Solver(); solver.add(given, z3.Not(part)); solver.set("timeout", 5000); ok = ok and (solver.check() == z3.unsat or prove.second(solver, 120) == "unsat")
    failed += not ok; print("PROVED" if ok else "NOT PROVED", what)
is_clone = z3.Extract(63, 0, r[0]) == 56; answer = z3.BitVec("answer", 64); by_c = [e for e in ends if z3.Solver().check(e.c, is_clone) == z3.unsat]; by_linux = [e for e in ends if e not in by_c]
claim("every way is one of these, and each ends", z3.BoolVal(len(by_c) == 1 and len(by_linux) in (1, 2) and len(calls) == 2), z3.BoolVal(True)); claim("all numbers have a way", z3.Or([e.c for e in ends]), z3.BoolVal(True))
c = next(x for x in calls if x[0] == "C"); l = next(x for x in calls if x[0] == "Linux"); e = by_c[0]
claim("the C code gets the number, and rdi, rsi, rdx, r10, r8 and r9 in this order", z3.And(c[1] == r[0], *[p == r[k] for p, k in zip(c[2], (4, 3, 2, 7, 5, 6))]), e.c)
claim("its stack is a multiple of 16, below the caller's by 128 bytes or more, and its arguments are in the frame", z3.And(c[3] & 15 == 0, c[3] == (r[28] - 128) & ~15, c[4] == c[3] + 64), e.c)
kept = lambda e, but=(): ([e.get(AO[k], 64) == r[k] for k in list(range(1, 9)) + list(range(19, 30)) if k not in but] + [e.get(SP, 64) == sp])
claim("after it, x1 to x8, x19 to x29 and sp are as before, but for the return address that it took from x28", z3.And(*kept(e, (28,)), e.get(AO[28], 64) == r[28] + 8), e.c); claim("it goes back to the caller with the C code's answer", z3.And(e.pc == word(M, r[28]), e.get(AO[0], 64) == answer), e.c)
claim("clone: Linux gets the flags and the stack, and zeros", z3.And(l[1] == 220, l[2][0] == r[4], l[2][1] == r[3], *[v == 0 for v in l[2][2:]]), is_clone)
for e in by_linux:
    claim("clone: x1 to x8, x19 to x27, x29 and sp are as before, and it goes back to the caller", z3.And(*kept(e, (28,)), e.pc == word(M, r[28]), e.get(AO[0], 64) == answer), z3.And(e.c, is_clone))
    claim("clone: x28 is the parent's, or 128 below the child's new stack", e.get(AO[28], 64) == z3.If(answer == 0, r[3] - 128, r[28] + 8), z3.And(e.c, is_clone))
sys.exit(bool(failed))
