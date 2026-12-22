# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""registers.py: proves of the bytes in compiler/backend/runtime_macos/src/blobs.rt that the routine for system calls on macOS and iOS gives the call's number and arguments to the C
code in the right places, and comes back to its caller with every register that has a value as it was, for any registers and memory. ../arm64/system/registers.py does this for Linux.

The C code is taken to keep x19 to x29, sp and the lower halves of v8 to v15, as its compiler promises, and to write only below its own stack pointer and where the caller's arguments
lead, which is not the routine's frame. What the C code (asm/emu.c) does in each call is tested, not proved. The models of the processor are Valgrind's; see ../arm64/proof/prove.py."""
import os, re, sys
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, f"{here}/../arm64/proof")
import prove, z3
from prove import A, AO, AV, V, simplify
text = open(f"{here}/../../compiler/backend/runtime_macos/src/blobs.rt").read(); text = text[text.index("fn system_call()"):]
code = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})\b", text[:text.index("}")])); SP = A.registers["xsp"][0]; FRAME = 384
r = [z3.BitVec(f"x{k}", 64) for k in range(31)]; v = [z3.BitVec(f"v{k}", 128) for k in range(32)]; sp = z3.BitVec("sp", 64); M = prove.M0; calls = []; failed = 0; left = []
def word(m, at): return prove.join([z3.Select(m, simplify(at + k)) for k in range(8)])
def fresh(n, w=64): return z3.FreshConst(z3.BitVecSort(w), n)
def instead(pc, s):
    w = int.from_bytes(code[pc - prove.BASE:][:4], "little"); by = (w & 0x3ffffff ^ 0x2000000) - 0x2000000; to = pc - prove.BASE + 4 * by
    if w >> 26 == 0x25:     # bl: the C code
        at = s.get(SP, 64); calls.append((to, s.c, [s.get(AO[k], 64) for k in range(3)], [word(s.m, simplify(at + 64 + 8 * k)) for k in range(6)], at, s.m)); after = z3.FreshConst(M.sort(), "after")
        for k in range(8): after = z3.Store(after, simplify(r[28] + k), z3.Select(s.m, simplify(r[28] + k)))     # and where it goes back to
        for k in range(FRAME): after = z3.Store(after, simplify(at + k), z3.Select(s.m, simplify(at + k)))     # the routine's own frame
        s.m = after
        for k in list(range(19)) + [30]: s.put(AO[k], fresh(f"any{k}"))
        for k in range(32): s.put(AV[k], fresh(f"any_v{k}", 128) if not 8 <= k < 16 else z3.Concat(fresh(f"any_v{k}"), z3.Extract(63, 0, s.get(AV[k], 128))))
        s.put(AO[0], z3.BitVec("answer", 64)); return pc + 4
    if w >> 26 == 5 and to > last: left.append((s.c, [s.get(AO[k], 64) for k in range(3)], s.get(SP, 64))); s.c = z3.BoolVal(False); return pc + 4     # the end of a thread, which doesn't come back
# The routine ends at the last `br x16`, and the C code follows.
last = max(k for k in range(0, min(len(code), 1024), 4) if code[k:k + 4] == bytes.fromhex("00021fd6"))
prove.IS_LINKED, prove.INSTEAD, prove.FROM_TABLE, prove.TABLE = True, instead, lambda at, size: None, lambda s, to: None
class Stop:
    def __contains__(_, pc): return False
prove.STOP = Stop(); s = prove.State(prove.collections.defaultdict(lambda: V(0, 256)), M, z3.BoolVal(True))
for k in range(31): s.put(AO[k], r[k])
for k in range(32): s.put(AV[k], v[k])
s.put(SP, sp); s.put(A.registers["cc_op"][0], V(0, 64)); s.c = sp & 15 == 0
# macOS' stack, the program's own stack, a new thread's stack and the routine's frame are apart, as the thread's start and the heap make them.
apart = z3.And(z3.ULT(sp, V(1 << 47, 64)), z3.UGT(sp, V(1 << 32, 64)), z3.ULT(r[28], V(1 << 47, 64)), z3.Or(z3.ULT(r[28] + 8, sp - (1 << 14)), z3.UGT(r[28], sp)), z3.ULT(r[3], V(1 << 47, 64)), z3.Or(z3.ULT(r[3], sp - (1 << 14)), z3.UGT(r[3] - 512, sp)), z3.UGT(r[3], V(1 << 32, 64)), z3.Implies(r[0] == 56, z3.Or(z3.ULT(r[28] + 8, r[3] - 512), z3.UGE(r[28], r[3]))))
ends = [e for e in prove.run(A, code, s, 400) if not z3.is_false(simplify(e.c))]
def claim(what, holds, given):
    global failed
    ok = True
    for part in holds.children() if z3.is_and(holds) else [holds]:
        if z3.is_true(simplify(part)): continue
        solver = z3.Solver(); solver.add(given, apart, z3.Not(part)); solver.set("timeout", 5000); ok = ok and (solver.check() == z3.unsat or prove.second(solver, 120) == "unsat")
    failed += not ok; print("PROVED" if ok else "NOT PROVED", what)
def outside(term):
    """The same term, where what is read of the program's stack is read before what was stored in the routine's frame: the 384 bytes below sp, which the first claim says are apart."""
    found, todo, seen = [], [term], set()
    while todo:
        t = todo.pop()
        if t.get_id() in seen: continue
        seen.add(t.get_id())
        if z3.is_select(t) and z3.is_bv_value(simplify(t.arg(1) - r[28])) and simplify(t.arg(1) - r[28]).as_long() < 8:
            m = t.arg(0)
            while z3.is_store(m):
                by, own = simplify(m.arg(1) - sp), simplify(m.arg(1) - t.arg(1))
                if z3.is_bv_value(by) and by.as_long() >= (1 << 64) - FRAME or z3.is_bv_value(own) and own.as_long(): m = m.arg(0)
                elif z3.is_bv_value(own): m = None; found.append((t, outside(m0.arg(2)) if (m0 := next(x for x in chain(t.arg(0)) if z3.is_bv_value(o := simplify(x.arg(1) - t.arg(1))) and o.as_long() == 0)) is not None else t)); break
                else: break
            if m is not None: found.append((t, z3.Select(m, t.arg(1))))
        else: todo += t.children()
    return simplify(z3.substitute(term, *found)) if found else term
def chain(m):
    while z3.is_store(m): yield m; m = m.arg(0)
claim("the routine's frame and the program's stack are apart", z3.And(*[z3.Or(z3.ULT(r[28] + k, sp - FRAME), z3.UGE(r[28] + k, sp)) for k in range(8)]), sp & 15 == 0)
number = r[0]; answer = z3.BitVec("answer", 64); table = (r[17] + 0x3000 + 0xfff) & ~0x3fff; aligned = sp & 15 == 0
claim("every way is one of three: a call of the C code, a new thread, a thread's end", z3.BoolVal(len(calls) == 2 and len(ends) == 2 and len(left) == 1), aligned)
claim("each number has the way that is meant for it", z3.And(*[c[1] == z3.And(aligned, number == 56 if c is new else z3.And(number != 56, number != 0x1000)) for new in [next(x for x in calls if z3.Solver().check(x[1], number != 56) == z3.unsat)] for c in calls]), z3.BoolVal(True))
new = next(x for x in calls if z3.Solver().check(x[1], number != 56) == z3.unsat); c = next(x for x in calls if x is not new)
claim("the C code gets the number, the arguments' place and the table of the system's functions", z3.And(c[2][0] == number, c[2][1] == c[4] + 64, c[2][2] == table), c[1])
claim("the arguments are rdi, rsi, rdx, r10, r8 and r9 in this order", z3.And(*[p == r[k] for p, k in zip(c[3], (4, 3, 2, 7, 5, 6))]), c[1])
claim("its stack is a multiple of 16", z3.And(c[4] & 15 == 0, new[4] & 15 == 0), aligned)
for e in ends:
    which = "a call" if z3.Solver().check(e.c, number == 56) == z3.unsat else "a new thread, in the old one"
    claim(f"{which}: x1 to x8, x19 to x27, x29 and sp are as before, and x28 but for the return address that it took", z3.And(*[e.get(AO[k], 64) == r[k] for k in [*range(1, 9), *range(19, 28), 29]], e.get(SP, 64) == sp, e.get(AO[28], 64) == r[28] + 8), e.c)
    claim(f"{which}: all 128 bits of v0 to v15 are as before", z3.And(*[e.get(AV[k], 128) == v[k] for k in range(16)]), e.c)
    claim(f"{which}: it goes back to the caller with the answer", z3.And(outside(e.pc) == word(M, r[28]), e.get(AO[0], 64) == answer), e.c)
at = simplify((r[3] - 256) & ~15); m = new[5]; saved = [(0, word(M, r[28])), (8, r[3] - 128)] + [(16 + 8 * k, r[1 + k]) for k in range(8)] + [(80 + 8 * k, x) for k, x in enumerate((r[19], r[20], r[21], r[22], r[23], r[29]))]
claim("a new thread: it gets the table and the place of what it starts with, on its own stack", z3.And(new[2][0] == table, new[2][2] == at), new[1])
claim("a new thread: there are the return address, its stack 128 below, and x1 to x8, x19 to x23 and x29", z3.And(*[outside(simplify(word(m, simplify(at + o)))) == x for o, x in saved]), new[1])
claim("a thread's end: the C code gets the table and the memory to give back", z3.And(left[0][1][0] == table, left[0][1][1] == r[4], left[0][1][2] == r[3]), left[0][0])
sys.exit(bool(failed))
