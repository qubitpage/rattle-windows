# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""prove.py X86 ARM64 [PART/PARTS] [SECONDS]: proves with Z3 and Bitwuzla that each piece of translated code does what its x86-64 code does, for
every content of the registers and the memory.

X86 is a file of cases.py's, and ARM64 what translate.rt makes of it. What each instruction means is taken from Valgrind's models of
the two processors (pyvex), so an error would have to be in both that and the translator to go unseen. Arithmetic on floats is a
function that the solvers know nothing of but its name: the proof is that both sides give the same operands to the same IEEE operation, with
the default rounding, up to which NaN comes out. Each piece runs alone, so this says nothing of other threads."""
import collections, functools, re, struct, sys, time
import archinfo, pyvex, z3
from z3 import BitVecVal as V, Extract, Concat, If, ZeroExt, SignExt, LShR, UDiv, URem, simplify
X, A = archinfo.ArchAMD64(), archinfo.ArchAArch64()
NAMES = "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15".split()
TO = [0, 1, 2, 19, 28, 29, 3, 4, 5, 6, 7, 8, 20, 21, 22, 23]
XO = {n: X.registers[n][0] for n in NAMES}; AO = {k: A.registers[f"x{k}"][0] for k in range(31)}
XV = [X.registers[f"xmm{k}"][0] if f"xmm{k}" in X.registers else X.registers[f"ymm{k}"][0] for k in range(16)]; AV = [A.registers[f"q{k}"][0] for k in range(32)]
class Unknown(Exception): pass
def bit(c): return If(c, V(1, 1), V(0, 1))
def b64(c): return If(c, V(1, 64), V(0, 64))
def lanes(v, w): n = v.size() // w; return [Extract(w * k + w - 1, w * k, v) for k in range(n)]
def join(l): return Concat(*reversed(l)) if len(l) > 1 else l[0]
F64, F32, RNE = z3.Float64(), z3.Float32(), z3.RNE()
def fp(v): return z3.fpBVToFP(v, F64 if v.size() == 64 else F32)
def bits_of(f): return z3.fpToIEEEBV(f)
ARCH = None
# Valgrind makes two operations of one here, and so rounds twice where both processors round once: ARM64's `fmla` on vectors, and
# x86-64's conversion of 64-bit integers to singles. What the first made within one instruction is kept here, so that the second is right.
WITHIN = {}
def to_int(x, w):
    """Toward zero. What doesn't fit gives x86-64 the least number, and ARM64 the nearest one, or 0 for NaN."""
    f = fp(x); sort = f.sort(); lo, hi = z3.fpSignedToFP(z3.RTZ(), V(1 << w - 1, w), sort), z3.fpNeg(z3.fpSignedToFP(z3.RTZ(), V(1 << w - 1, w), sort)); t = z3.fpRoundToIntegral(z3.RTZ(), f)
    fits = z3.And(z3.fpGEQ(t, lo), z3.fpLT(t, hi)); r = z3.fpToSBV(z3.RTZ(), f, z3.BitVecSort(w)); least = V(1 << w - 1, w)
    if ARCH is X: return If(fits, r, least)
    return If(z3.fpIsNaN(f), V(0, w), If(fits, r, If(z3.fpLT(f, lo), least, ~least)))
UF = {}
def uf(name, size, *args):
    args = [simplify(x) for x in args]
    if name in ("add", "mul"): args = sorted(args, key=lambda e: e.sexpr())
    if name == "fma": args = sorted(args[:2], key=lambda e: e.sexpr()) + [args[2]]
    key = (name, tuple(a.size() for a in args), size)
    if key not in UF: UF[key] = z3.Function(f"{name}_{'_'.join(str(a.size()) for a in args)}", *[z3.BitVecSort(a.size()) for a in args], z3.BitVecSort(size))
    return UF[key](*args)
def number(e):
    e = simplify(e)
    if not z3.is_bv_value(e): raise Unknown("a rounding mode or flag kind that isn't constant")
    return e.as_long()
def nearest(rm):
    if number(rm) & 3: raise Unknown("another rounding")
# ---------------------------------------------------------------- the flags, as Valgrind keeps them: a kind and what it came of
def x86_flags(op, a, b, n):
    """O S Z C, each a condition. Parity isn't modelled, as no translated code reads it but after a comparison of floats."""
    k = number(op)
    if k == 0: g = lambda i: Extract(i, i, a) == 1; return g(11), g(7), g(6), g(0), g(2)
    kinds = "ADD SUB ADC SBB LOGIC INC DEC SHL SHR ROL ROR UMUL SMUL".split()
    if k <= 52: name, w = kinds[(k - 1) // 4], 8 << (k - 1) % 4
    else: name, w = ["ANDN", "BLSI", "BLSMSK", "BLSR"][(k - 53) // 2], [32, 64][(k - 53) % 2]
    if k > 60: raise Unknown(f"flag kind {k}")
    x, y, o = Extract(w - 1, 0, a), Extract(w - 1, 0, b), Extract(w - 1, 0, n); top = lambda v: Extract(w - 1, w - 1, v) == 1; F = z3.BoolVal(False); P = None
    def out(r, c, v): return v, top(r), r == 0, c, P
    if name == "ADD": r = x + y; return out(r, z3.ULT(r, x), top((x ^ ~y) & (x ^ r)))
    if name == "SUB": r = x - y; return out(r, z3.ULT(x, y), top((x ^ y) & (x ^ r)))
    if name == "ADC": c = o & 1; y = y ^ c; r = x + y + c; return out(r, If(c == 0, z3.ULT(r, x), z3.ULE(r, x)), top((x ^ ~y) & (x ^ r)))
    if name == "SBB": c = o & 1; y = y ^ c; r = x - y - c; return out(r, If(c == 0, z3.ULT(x, y), z3.ULE(x, y)), top((x ^ y) & (x ^ r)))
    if name in ("LOGIC", "ANDN"): return out(x, F, F)
    c = Extract(0, 0, n) == 1
    if name == "INC": return out(x, c, x == V(1 << w - 1, w))
    if name == "DEC": return out(x, c, x == V((1 << w - 1) - 1, w))
    if name == "SHL": return out(x, top(y), top(y ^ x))
    if name == "SHR": return out(x, Extract(0, 0, y) == 1, top(y ^ x))
    if name == "UMUL": p = ZeroExt(w, x) * ZeroExt(w, y); c = Extract(2 * w - 1, w, p) != 0; return out(Extract(w - 1, 0, p), c, c)
    if name == "SMUL": p = SignExt(w, x) * SignExt(w, y); c = p != SignExt(w, Extract(w - 1, 0, p)); return out(Extract(w - 1, 0, p), c, c)
    if name == "BLSI": return out(x, y != 0, F)
    if name == "BLSR": return out(x, y == 0, F)
    raise Unknown(f"flags of {name}")
def x86_condition(c, f):
    o, s, z, cy, p = f
    if c // 2 == 5 and p is None: raise Unknown("parity")
    v = [lambda: o, lambda: cy, lambda: z, lambda: z3.Or(cy, z), lambda: s, lambda: p, lambda: s != o, lambda: z3.Or(z, s != o)][c // 2]()
    return z3.Not(v) if c & 1 else v
def arm_flags(op, a, b, n):
    k = number(op)
    if k == 0: g = lambda i: Extract(i, i, a) == 1; return g(31), g(30), g(29), g(28)
    name, w = ["ADD", "SUB", "ADC", "SBC", "LOGIC"][(k - 1) // 2], [32, 64][(k - 1) % 2]
    x, y, o = Extract(w - 1, 0, a), Extract(w - 1, 0, b), Extract(w - 1, 0, n); top = lambda v: Extract(w - 1, w - 1, v) == 1
    if name == "ADD": r = x + y; return top(r), r == 0, z3.ULT(r, x), top((r ^ x) & (r ^ y))
    if name == "SUB": r = x - y; return top(r), r == 0, z3.UGE(x, y), top((x ^ y) & (x ^ r))
    if name == "ADC": c = o & 1; r = x + y + c; return top(r), r == 0, If(c == 1, z3.ULE(r, x), z3.ULT(r, x)), top((r ^ x) & (r ^ y))
    if name == "SBC": c = o & 1; r = x - y - (c ^ 1); return top(r), r == 0, If(c == 1, z3.UGE(x, y), z3.UGT(x, y)), top((x ^ y) & (x ^ r))
    return top(x), x == 0, z3.BoolVal(False), z3.BoolVal(False)
def arm_condition(c, f):
    n, z, cy, v = f
    r = [lambda: z, lambda: cy, lambda: n, lambda: v, lambda: z3.And(cy, z3.Not(z)), lambda: n == v, lambda: z3.And(z3.Not(z), n == v), lambda: z3.BoolVal(True)][c // 2]()
    return z3.Not(r) if c & 1 and c != 15 else r
def low_halves(w, shift): return V(sum((1 << shift) - 1 << at for at in range(0, w, 2 * shift)), w)
def pairwise(v, shifts):
    """How Valgrind counts the bits that are set: in pairs of bits, then of pairs, and so on."""
    for shift in shifts: m = low_halves(v.size(), shift); v = (v & m) + (LShR(v, shift) & m)
    return v
def set_bits(x): return z3.Sum([ZeroExt(7, Extract(k, k, x)) for k in range(8)])
def by_bytes(parts):
    while len(parts) > 1: parts = [x + y for x, y in zip(parts[::2], parts[1::2])]
    return parts[0]
LEMMAS = set()
def population(v):
    """The same count in the order of ARM64's `cnt` and `addv`, which is proved here, once for each size: first that what the bytes hold
    after three steps is their count, then for any counts of up to 8 that the other steps add them."""
    w = v.size()
    if w not in LEMMAS:
        t, solver = z3.BitVec("t", w), z3.Solver()
        for k, (x, y) in enumerate(zip(lanes(pairwise(t, (1, 2, 4)), 8), lanes(t, 8))): assert solver.check(x != set_bits(y)) == z3.unsat
        parts = [z3.BitVec(f"count{k}", 8) for k in range(w // 8)]; solver.add([z3.ULE(x, 8) for x in parts]); shifts = [k for k in (8, 16, 32) if k < w]
        assert solver.check(pairwise(join(parts), shifts) != ZeroExt(w - 8, by_bytes(parts))) == z3.unsat; LEMMAS.add(w)
    return ZeroExt(w - 8, by_bytes([set_bits(x) for x in lanes(v, 8)]))
def sum_of_8(parts):
    """The sum of 8 bytes, in the order of ARM64's `uaddlp`: pairs, then pairs of those. It is proved here, once for each step, that a sum of
    two fits in twice the bits, whatever it is extended to; the rest is that sums can be taken in any order."""
    w = 8
    while w < 64:
        if ("sum", w) not in LEMMAS:
            x, y = z3.BitVecs("x y", w); solver = z3.Solver(); assert solver.check(ZeroExt(64 - w, x) + ZeroExt(64 - w, y) != (ZeroExt(64 - 2 * w, ZeroExt(w, x) + ZeroExt(w, y)) if w < 32 else ZeroExt(w, x) + ZeroExt(w, y))) == z3.unsat; LEMMAS.add(("sum", w))
        parts = [ZeroExt(w, x) + ZeroExt(w, y) for x, y in zip(parts[::2], parts[1::2])]; w *= 2
    return parts[0]
def place(is_deposit, k, src, mask, r, at):
    """What `pdep` and `pext` do for place `k` of the mask, once `at` places below it were set."""
    m = LShR(mask, k) & 1; return r | ((LShR(src, at) & m) << k if is_deposit else (LShR(src, k) & m) << at), at + m
def helper(name, a):
    if name == "amd64g_calculate_condition": return b64(x86_condition(number(a[0]), x86_flags(*a[1:])))
    if name == "amd64g_calculate_rflags_c": return b64(x86_flags(*a)[3])
    if name == "amd64g_calculate_rflags_all":
        o, s, z, c, p = x86_flags(*a); return b64(o) << 11 | b64(s) << 7 | b64(z) << 6 | b64(c) | (b64(p) << 2 if p is not None else z3.BitVec("parity", 64) & 4)
    if name == "arm64g_calculate_condition": k = number(a[0]); return b64(arm_condition(k >> 4, arm_flags(V(k & 15, 64), *a[1:])))
    if name in ("arm64g_calculate_flag_n", "arm64g_calculate_flag_z", "arm64g_calculate_flag_c", "arm64g_calculate_flag_v"): return b64(arm_flags(*a)["nzcv".index(name[-1])])
    if name == "arm64g_calculate_flags_nzcv": f = arm_flags(*a); return b64(f[0]) << 31 | b64(f[1]) << 30 | b64(f[2]) << 29 | b64(f[3]) << 28
    if name in ("amd64g_calculate_pdep", "amd64g_calculate_pext"):
        src, mask = a; r, at = V(0, 64), V(0, 64)
        for k in range(64): r, at = place(name[-1] == "p", k, src, mask, r, at)
        return r
    if name == "amd64g_calculate_mmx_pmaddwd": x, y = lanes(a[0], 16), lanes(a[1], 16); p = [SignExt(16, u) * SignExt(16, v) for u, v in zip(x, y)]; return Concat(p[2] + p[3], p[0] + p[1])
    if name == "amd64g_calculate_mmx_psadbw": return sum_of_8([If(z3.UGT(u, v), u - v, v - u) for u, v in zip(lanes(a[0], 8), lanes(a[1], 8))])
    raise Unknown(f"helper {name}")
# ---------------------------------------------------------------- the operations
def compare(a, b): x, y = fp(a), fp(b); return If(z3.Or(z3.fpIsNaN(x), z3.fpIsNaN(y)), V(0x45, 32), If(z3.fpLT(x, y), V(1, 32), If(z3.fpEQ(x, y), V(0x40, 32), V(0, 32))))
def clamp(v, w, signed_in, signed_out):
    """`v` has more bits than `w`."""
    n = v.size(); lo, hi = (-(1 << w - 1), (1 << w - 1) - 1) if signed_out else (0, (1 << w) - 1)
    if signed_in: return If(v < V(lo, n), V(lo, w), If(v > V(hi, n), V(hi, w), Extract(w - 1, 0, v)))
    return If(z3.UGT(v, V(hi, n)), V(hi, w), Extract(w - 1, 0, v))
def count(v, trailing, w):
    r = V(w, v.size())
    for k in (range(w - 1, -1, -1) if trailing else range(w)): r = If(Extract(k, k, v) == 1, V(k if trailing else w - 1 - k, v.size()), r)
    return r
def shift(a, n, kind, w):
    n = ZeroExt(a.size() - n.size(), n) if n.size() < a.size() else Extract(a.size() - 1, 0, n)
    return {"Shl": a << n, "Shr": LShR(a, n), "Sar": a >> n}[kind]
ARITH = {"Add": "add", "Sub": "sub", "Mul": "mul", "Div": "div"}
def quotient(x, y):
    """Without a sign. Numbers whose upper halves are 0 are the same numbers with half the bits, and so is their quotient (y isn't 0)."""
    w = x.size(); h = w // 2; x, y = simplify(x), simplify(y); upper = lambda v: simplify(Extract(w - 1, h, v))
    if w == 64 and z3.is_bv_value(upper(x)) and z3.is_bv_value(upper(y)) and upper(x).as_long() == upper(y).as_long() == 0: return ZeroExt(h, UDiv(Extract(h - 1, 0, x), Extract(h - 1, 0, y)))
    return UDiv(x, y)
def signed_quotient(x, y):
    """With one. Numbers of 64 bits that are numbers of 32 with their sign have the quotient of those, but for the one that needs a bit more (y isn't 0; `control.py` checks this for fewer bits)."""
    w = x.size(); h = w // 2; x, y = simplify(x), simplify(y)
    for v in (x, y):
        z = z3.Solver(); z.set("timeout", 2000)
        if w != 64 or z.check(Extract(w - 1, h, v) != Extract(h - 1, 0, v) >> h - 1) != z3.unsat: return x / y
    a, b = simplify(Extract(h - 1, 0, x)), simplify(Extract(h - 1, 0, y)); return If(z3.And(a == V(1 << h - 1, h), b == V(-1, h)), V(1 << h - 1, w), SignExt(h, a / b))
def operate(op, a):
    o = op[4:]; m = re.fullmatch(r"(Add|Sub|Mul|And|Or|Xor)(8|16|32|64)", o)
    if m: x, y = a; return {"Add": lambda: x + y, "Sub": lambda: x - y, "Mul": lambda: x * y, "And": lambda: x & y, "Or": lambda: x | y, "Xor": lambda: x ^ y}[m[1]]()
    if o in ("And1", "Or1", "Xor1"): return a[0] & a[1] if o == "And1" else a[0] | a[1] if o == "Or1" else a[0] ^ a[1]
    m = re.fullmatch(r"(Shl|Shr|Sar)(8|16|32|64)", o)
    if m: return shift(a[0], a[1], m[1], int(m[2]))
    m = re.fullmatch(r"(?:Cas|Exp)?Cmp(EQ|NE|LT|LE)(8|16|32|64)([SU]?)", o)
    if m: x, y = a; return bit({"EQ": lambda: x == y, "NE": lambda: x != y, "LTS": lambda: x < y, "LES": lambda: x <= y, "LTU": lambda: z3.ULT(x, y), "LEU": lambda: z3.ULE(x, y)}[m[1] + (m[3] if m[1][0] == "L" else "")]())
    if re.fullmatch(r"Not\d+", o): return ~a[0]
    m = re.fullmatch(r"(\d+)([SU]?)to(\d+)", o)
    if m:
        f, t = int(m[1]), int(m[3]); v = a[0]
        return Extract(t - 1, 0, v) if t < f else (SignExt if m[2] == "S" else ZeroExt)(t - f, v)
    m = re.fullmatch(r"(V?)(\d+)(HI|HL|LO)?to(\d+)", o) or re.fullmatch(r"(V?)(\d+)()(?:HI)to(\d+)", o)
    if m:
        f, t = int(m[2]), int(m[4]); v = a[0]
        if o.endswith("HIto64") or m[3] == "HI": return Extract(f - 1, f - t, v)
        if m[3] == "HL": return Concat(a[0], a[1])
        return Extract(t - 1, 0, v)
    if o in ("64HLtoV128", "V128HLtoV256", "32HLto64", "64HLto128", "16HLto32"): return Concat(a[0], a[1])
    if o == "64x4toV256": return Concat(*a)
    if o in ("V128to64", "V128to32", "V256toV128_0", "128to64"): return Extract(int(re.search(r"to(?:V)?(\d+)", o)[1]) - 1, 0, a[0])
    if o in ("V128HIto64", "128HIto64", "V256toV128_1", "64HIto32"): return Extract(a[0].size() - 1, a[0].size() // 2, a[0])
    m = re.fullmatch(r"(8|16|32|64)UtoV128", o)
    if m: return ZeroExt(128 - int(m[1]), a[0])
    if o in ("ReinterpF64asI64", "ReinterpI64asF64", "ReinterpF32asI32", "ReinterpI32asF32", "ReinterpV128asI128", "ReinterpI128asV128"): return a[0]
    if o == "SetV128lo64": return Concat(Extract(127, 64, a[0]), a[1])
    if o == "SetV128lo32": return Concat(Extract(127, 32, a[0]), a[1])
    m = re.fullmatch(r"Mull([SU])(8|16|32|64)", o)
    if m: w = int(m[2]); e = SignExt if m[1] == "S" else ZeroExt; return e(w, a[0]) * e(w, a[1])
    m = re.fullmatch(r"DivMod([SU]?)(64|128|32)([SU]?)to(32|64)", o)
    if m:
        w = int(m[4]); n, d = a; signed = "S" in m[1] + m[3]; d2 = (SignExt if signed else ZeroExt)(w, d)
        # Where the upper half is only the sign or zeros, and the quotient fits, this is the division of the lower half.
        hi, lo = simplify(Extract(2 * w - 1, w, n)), Extract(w - 1, 0, n); z = z3.Solver(); z.set("timeout", 2000)
        if z.check(hi != (lo >> w - 1 if signed else V(0, w))) == z3.unsat: q = lo / d if signed else UDiv(lo, d); return Concat(lo - q * d, q)
        if w == 64 and not signed: GIVEN.append(z3.ULT(Extract(127, 64, n), d))
        q = n / d2 if signed else UDiv(n, d2); r = n - q * d2; return Concat(Extract(w - 1, 0, r), Extract(w - 1, 0, q))
    m = re.fullmatch(r"Div([SU])(32|64)", o)
    if m: x, y = a; return If(y == 0, V(0, y.size()), signed_quotient(x, y) if m[1] == "S" else quotient(x, y))
    m = re.fullmatch(r"(Clz|Ctz|PopCount)(Nat)?(32|64)", o)
    if m:
        if m[1] == "PopCount": return z3.Sum([ZeroExt(a[0].size() - 1, Extract(k, k, a[0])) for k in range(int(m[3]))])
        return count(a[0], m[1] == "Ctz", int(m[3]))
    # Floats, one at a time.
    m = re.fullmatch(r"(Add|Sub|Mul|Div)F(32|64)", o)
    if m: nearest(a[0]); return uf(ARITH[m[1]], int(m[2]), a[1], a[2])
    m = re.fullmatch(r"(Add|Sub|Mul|Div)(32|64)F0x\d", o)
    if m: w = int(m[2]); return Concat(Extract(127, w, a[0]), uf(ARITH[m[1]], w, Extract(w - 1, 0, a[0]), Extract(w - 1, 0, a[1])))
    m = re.fullmatch(r"SqrtF(32|64)", o)
    if m: nearest(a[0]); return uf("sqrt", int(m[1]), a[1])
    m = re.fullmatch(r"Sqrt(32|64)F0x\d", o)
    if m: w = int(m[1]); return Concat(Extract(127, w, a[0]), uf("sqrt", w, Extract(w - 1, 0, a[0])))
    m = re.fullmatch(r"(Add|Sub|Mul|Div)(32|64)Fx\d", o)
    if m:
        if len(a) == 3: nearest(a[0]); a = a[1:]
        w = int(m[2]); of = next((WITHIN[x.get_id()] for x in a if x.get_id() in WITHIN), None)
        if ARCH is A and m[1] in ("Add", "Sub") and of is not None:
            c = a[0]; x, y = of[1:]; return join([uf("fma", w, p, q, r) for p, q, r in zip(lanes(x, w), lanes(y, w), lanes(c, w))]) if m[1] == "Add" else uf("fmls", 128, c, x, y)
        r = join([uf(ARITH[m[1]], w, x, y) for x, y in zip(lanes(a[0], w), lanes(a[1], w))])
        if ARCH is A and m[1] == "Mul": r = simplify(r); WITHIN[r.get_id()] = (r, *a)
        return r
    m = re.fullmatch(r"Sqrt(32|64)Fx\d", o)
    if m:
        if len(a) == 2: nearest(a[0]); a = a[1:]
        w = int(m[1]); return join([uf("sqrt", w, x) for x in lanes(a[0], w)])
    m = re.fullmatch(r"MAddF(32|64)", o)
    if m: nearest(a[0]); return uf("fma", int(m[1]), a[1], a[2], a[3])
    if o in ("CmpF64", "CmpF32"): return compare(*a)
    # Conversions are the real ones, as Valgrind makes one of ours from two of its own.
    if o in ("F32toF64",): return bits_of(z3.fpFPToFP(RNE, fp(a[0]), F64))
    if o == "F64toF32" and a[1].get_id() in WITHIN: nearest(a[0]); return bits_of(z3.fpSignedToFP(RNE, WITHIN[a[1].get_id()][1], F32))
    if o in ("F64toF32",): nearest(a[0]); return bits_of(z3.fpFPToFP(RNE, fp(a[1]), F32))
    m = re.fullmatch(r"I(32|64)StoF(32|64)", o)
    if m:
        if len(a) == 2: nearest(a[0]); a = a[1:]
        r = simplify(bits_of(z3.fpSignedToFP(RNE, a[0], F64 if m[2] == "64" else F32)))
        if ARCH is X and m[1] + m[2] == "6464": WITHIN[r.get_id()] = (r, a[0])
        return r
    m = re.fullmatch(r"I32StoF32x4(_DEP)?|I32StoF32x4", o)
    if m: a = a[1:] if len(a) == 2 else a; return join([bits_of(z3.fpSignedToFP(RNE, x, F32)) for x in lanes(a[0], 32)])
    m = re.fullmatch(r"I64StoF64x2", o)
    if m: a = a[1:] if len(a) == 2 else a; return join([bits_of(z3.fpSignedToFP(RNE, x, F64)) for x in lanes(a[0], 64)])
    m = re.fullmatch(r"F(32|64)toI(32|64)S(x\d)?(_RZ)?", o)
    if m:
        if len(a) == 2:
            if number(a[0]) & 3 != 3: raise Unknown("a conversion that doesn't round toward zero")
            a = a[1:]
        elif not m[4]: raise Unknown(op)
        return join([to_int(x, int(m[2])) for x in lanes(a[0], int(m[1]))])
    m = re.fullmatch(r"RoundF(32|64)toInt(E)?", o)
    if m: return uf(f"round{0 if m[2] else number(a[0]) & 3}", int(m[1]), a[-1])
    m = re.fullmatch(r"(Min|Max)(32|64)F(x\d|0x\d)", o)
    if m and ARCH is X:     # x86-64 gives the second where one is NaN or both are zeros
        a = a[1:] if len(a) == 3 else a; w = int(m[2]); r = [If(z3.fpLT(fp(x), fp(y)) if m[1] == "Min" else z3.fpGT(fp(x), fp(y)), x, y) for x, y in zip(lanes(a[0], w), lanes(a[1], w))]
        return join(r) if m[3][0] == "x" else join([r[0]] + lanes(a[0], w)[1:])
    if o == "NotV128": return ~a[0]
    m = re.fullmatch(r"ZeroHI(\d+)ofV128", o)
    if m: n = 128 - int(m[1]); return ZeroExt(128 - n, Extract(n - 1, 0, a[0]))
    m = re.fullmatch(r"(Neg|Abs)F(32|64)", o)
    if m: w = int(m[2]); t = V(1 << w - 1, w); return a[0] ^ t if m[1] == "Neg" else a[0] & ~t
    m = re.fullmatch(r"(Neg|Abs)(32|64)Fx\d", o)
    if m: w = int(m[2]); t = V(1 << w - 1, w); return join([x ^ t if m[1] == "Neg" else x & ~t for x in lanes(a[0], w)])
    m = re.fullmatch(r"Cmp(EQ|LT|LE|UN)(32|64)F(x\d|0x\d)", o)
    if m:
        w = int(m[2]); test = {"EQ": z3.fpEQ, "LT": z3.fpLT, "LE": z3.fpLEQ, "UN": lambda x, y: z3.Or(z3.fpIsNaN(x), z3.fpIsNaN(y))}[m[1]]
        r = [If(test(fp(x), fp(y)), V(-1, w), V(0, w)) for x, y in zip(lanes(a[0], w), lanes(a[1], w))]
        return join(r) if m[3][0] == "x" else join([r[0]] + lanes(a[0], w)[1:])
    # Whole vectors.
    if o in ("AndV128", "OrV128", "XorV128", "AndV256", "OrV256", "XorV256"): return a[0] & a[1] if o[0] == "A" else a[0] | a[1] if o[0] == "O" else a[0] ^ a[1]
    if o in ("ShlV128", "ShrV128"): n = ZeroExt(120, a[1]); return a[0] << n if o[2] == "l" else LShR(a[0], n)
    m = re.fullmatch(r"(Add|Sub|Mul|CmpEQ|CmpGT|Max|Min|Avg|QAdd|QSub|MulHi)(8|16|32|64)([SU]?)x(\d+)", o)
    if m:
        w, u = int(m[2]), m[3] == "U"; e = ZeroExt if u else SignExt; r = []
        for x, y in zip(lanes(a[0], w), lanes(a[1], w)):
            k = m[1]; gt = z3.UGT(x, y) if u else x > y
            r.append(x + y if k == "Add" else x - y if k == "Sub" else x * y if k == "Mul" else If(x == y, V(-1, w), V(0, w)) if k == "CmpEQ" else If(gt, V(-1, w), V(0, w)) if k == "CmpGT"
                else If(gt, x, y) if k == "Max" else If(gt, y, x) if k == "Min" else Extract(2 * w - 1, w, e(w, x) * e(w, y)) if k == "MulHi"
                else clamp((SignExt if not u else ZeroExt)(2, x) + e(2, y), w, True, not u) if k == "QAdd" else clamp(e(2, x) - e(2, y), w, True, not u) if k == "QSub" else Extract(w - 1, 0, LShR(ZeroExt(1, x) + ZeroExt(1, y) + 1, 1)))
        return join(r)
    m = re.fullmatch(r"(Shl|Shr|Sar)N(8|16|32|64)x(\d+)", o)
    if m: w = int(m[2]); n = ZeroExt(w - 8, a[1]) if w > 8 else a[1]; return join([shift(x, n, m[1], w) for x in lanes(a[0], w)])
    m = re.fullmatch(r"(Shl|Shr|Sar)(8|16|32|64)x(\d+)", o)
    if m: w = int(m[2]); return join([shift(x, y, m[1], w) for x, y in zip(lanes(a[0], w), lanes(a[1], w))])
    m = re.fullmatch(r"Sh(8|16|32|64)([SU])x(\d+)", o)
    if m:     # by the low byte of each lane, to the right where it is negative
        w = int(m[1]); r = []
        for x, y in zip(lanes(a[0], w), lanes(a[1], w)):
            y = Extract(7, 0, y); n = SignExt(w - 8, y) if w > 8 else y; r.append(If(y >= 0, x << n, LShR(x, -n) if m[2] == "U" else x >> -n))
        return join(r)
    m = re.fullmatch(r"Interleave(HI|LO)(8|16|32|64)x(\d+)", o)
    if m:
        w = int(m[2]); h, l = lanes(a[0], w), lanes(a[1], w); n = len(h) // 2; p = range(n, 2 * n) if m[1] == "HI" else range(n); return join([v for k in p for v in (l[k], h[k])])
    m = re.fullmatch(r"Cat(Odd|Even)Lanes(8|16|32|64)x(\d+)", o)
    if m: w = int(m[2]); s = 1 if m[1] == "Odd" else 0; return join(lanes(a[1], w)[s::2] + lanes(a[0], w)[s::2])
    m = re.fullmatch(r"Interleave(Odd|Even)Lanes(8|16|32|64)x(\d+)", o)
    if m: w = int(m[2]); s = 1 if m[1] == "Odd" else 0; h, l = lanes(a[0], w), lanes(a[1], w); return join([v for k in range(s, len(h), 2) for v in (l[k], h[k])])
    m = re.fullmatch(r"(Q?)NarrowBin(16|32|64)([SU]?)to(8|16|32)([SU]?)x(\d+)", o)
    if m:
        f, t = int(m[2]), int(m[4]); all_ = lanes(a[1], f) + lanes(a[0], f); return join([clamp(x, t, m[3] == "S", m[5] == "S") if m[1] else Extract(t - 1, 0, x) for x in all_])
    m = re.fullmatch(r"(Q?)NarrowUn(16|32|64)([SU]?)to(8|16|32)([SU]?)x(\d+)", o)
    if m: f, t = int(m[2]), int(m[4]); return join([clamp(x, t, m[3] == "S", m[5] == "S") if m[1] else Extract(t - 1, 0, x) for x in lanes(a[0], f)])
    m = re.fullmatch(r"Widen(8|16|32)([SU])to(16|32|64)x(\d+)", o)
    if m: f, t = int(m[1]), int(m[3]); return join([(SignExt if m[2] == "S" else ZeroExt)(t - f, x) for x in lanes(a[0], f)])
    m = re.fullmatch(r"Mull(Even)?(8|16|32)([SU])x(\d+)", o)
    if m:
        w = int(m[2]); e = SignExt if m[3] == "S" else ZeroExt; x, y = lanes(a[0], w), lanes(a[1], w)
        if m[1]: x, y = x[::2], y[::2]
        return join([e(w, p) * e(w, q) for p, q in zip(x, y)])
    if o == "PwExtUSMulQAdd8x16":
        p = [ZeroExt(8, x) * SignExt(8, y) for x, y in zip(lanes(a[0], 8), lanes(a[1], 8))]; return join([clamp(SignExt(1, x) + SignExt(1, y), 16, True, True) for x, y in zip(p[::2], p[1::2])])
    if o == "Cnt8x16": return join([z3.Sum([ZeroExt(7, Extract(k, k, x)) for k in range(8)]) for x in lanes(a[0], 8)])
    if o == "PermOrZero8x16": return join([If(Extract(7, 7, i) == 1, V(0, 8), x) for i, x in zip(lanes(a[1], 8), lanes(operate("Iop_Perm8x16", a), 8))])
    m = re.fullmatch(r"Perm8x16", o)
    if m:
        l = lanes(a[0], 8); r = []
        for i in lanes(a[1], 8):
            v = l[0]
            for k in range(1, 16): v = If(Extract(3, 0, i) == k, l[k], v)
            r.append(v)
        return join(r)
    m = re.fullmatch(r"GetElem(8|16|32|64)x(\d+)", o)
    if m: return lanes(a[0], int(m[1]))[number(a[1])]
    m = re.fullmatch(r"SetElem(8|16|32|64)x(\d+)", o)
    if m: l = lanes(a[0], int(m[1])); l[number(a[1])] = a[2]; return join(l)
    m = re.fullmatch(r"Dup(8|16|32|64)x(\d+)", o)
    if m: return join([a[0]] * int(m[2]))
    if o == "SliceV128": n = number(a[2]); return Extract(8 * n + 127, 8 * n, Concat(a[0], a[1]))
    m = re.fullmatch(r"Abs(8|16|32|64)x(\d+)", o)
    if m: return join([If(x < 0, -x, x) for x in lanes(a[0], int(m[1]))])
    m = re.fullmatch(r"(Reverse)(8|16|32)sIn(16|32|64)_x\d", o)
    if m: s, g = int(m[2]), int(m[3]); return join([join(list(reversed(lanes(x, s)))) for x in lanes(a[0], g)])
    if o == "GetMSBs8x16": return join([Extract(7, 7, x) for x in lanes(a[0], 8)])
    raise Unknown(op)
# ---------------------------------------------------------------- running a piece of code
TABLE = None     # for linked.py: the ways that a jump through a register can go, if it is by a table
BASE = 0x100000; STACK = 0x7ffe_0008_0000; S0 = z3.Array("stack", z3.BitVecSort(64), z3.BitVecSort(8))
class State:
    def __init__(s, regs, mem, cond, stack=None): s.r, s.m, s.c, s.stack, s.trap, s.touched = regs, mem, cond, S0 if stack is None else stack, False, ()
    def copy(s): o = State(s.r.copy(), s.m, s.c, s.stack); o.before, o.touched, o.unlike = getattr(s, "before", None), s.touched, getattr(s, "unlike", ()); return o
    def get(s, off, size):
        base = off & ~31; v = s.r[base]; k = (off - base) * 8; return Extract(k + size - 1, k, v)
    def put(s, off, v):
        base = off & ~31; o = s.r[base]; k = (off - base) * 8; n = k + v.size(); parts = ([Extract(255, n, o)] if n < 256 else []) + [v] + ([Extract(k - 1, 0, o)] if k else []); s.r[base] = simplify(Concat(*parts)) if len(parts) > 1 else v
    # The stack is apart from the rest of the memory: no piece of code is given an address in it but by its stack pointer.
    def on_stack(s, at, place=STACK):
        if IS_LINKED and not z3.is_bv_value(at): return False     # there all memory is one, and `rsp` is any address
        if z3.is_bv_value(at): return at.as_long() >> 20 == place >> 20
        solver = z3.Solver(); solver.set("timeout", 2000); return solver.check(s.c, Extract(63, 20, at) != place >> 20) == z3.unsat
    def load(s, at, size):
        at = simplify(at)
        if IS_LINKED and (found := FROM_TABLE(at, size)) is not None: return found
        if s.on_stack(at, BASE):     # a table or a constant in the code
            def byte(k):
                r = V(0, 8)
                for i in range(len(CODE)): r = If(at + k == BASE + i, V(CODE[i], 8), r)
                return r
            return simplify(join([byte(k) for k in range(size // 8)]))
        m = s.stack if s.on_stack(at) else s.m
        if IS_LINKED and m is s.m: s.touched += ((at, size // 8),)
        return simplify(join([z3.Select(m, at + k) for k in range(size // 8)]))
    def store(s, at, v):
        at = simplify(at)
        if IS_LINKED and not s.on_stack(at): s.touched += ((at, v.size() // 8),)
        for k in range(v.size() // 8):
            e = Extract(8 * k + 7, 8 * k, v)
            if s.on_stack(at): s.stack = z3.Store(s.stack, at + k, e)
            else: s.m = z3.Store(s.m, at + k, e)
def is_stop(arch, code): return code[:2] == b"\x0f\x0b" or code[:1] == b"\xcc" if arch is X else code[:4] == bytes(4) or code[3] == 0xd4 and code[2] & 0xe0 == 0x20
def size_of(t): return {"Ity_I1": 1, "Ity_I8": 8, "Ity_I16": 16, "Ity_I32": 32, "Ity_I64": 64, "Ity_I128": 128, "Ity_F32": 32, "Ity_F64": 64, "Ity_V128": 128, "Ity_V256": 256}[t]
RETURN = 0x7fff_0000_0000
@functools.lru_cache(4096)
def places(arm):
    """Where `divide`'s code is: all of it but the divisor's register is fixed."""
    def is_it(w):
        r = w[11] >> 16 & 31
        return w == [0xb5000082, 0x9ac00810 | r << 16, 0x9b008211 | r << 16, 0x14000010, 0xaa0203ef, 0xaa0003ee, 0xd280080d, 0xd37ffdec, 0x93cefdef, 0xd37ff9ce, 0xb500006c,
            0xeb0001ff | r << 16, 0x54000063, 0xcb0001ef | r << 16, 0xb24001ce, 0xd10005ad, 0xb5fffeed, 0xaa0f03f1, 0xaa0e03f0, 0xaa1003e0, 0xaa1103e2]
    w = [int.from_bytes(arm[k:k + 4], "little") for k in range(0, len(arm) // 4 * 4, 4)]
    return [4 * k for k in range(len(w) - 20) if w[k] == 0xb5000082 and is_it(w[k:k + 21])]
# The loops of `pext` and `pdep`, which take the source in x16 and the mask in x17, and give x15.
EXTRACT = b"".join(w.to_bytes(4, "little") for w in [0xd280000f, 0xd280002d, 0xb4000131, 0xcb1103ee, 0x8a0e022e, 0x8a0e020c, 0xb400004c, 0xaa0d01ef, 0xd37ff9ad, 0xca0e0231, 0x17fffff8])
DEPOSIT = b"".join(w.to_bytes(4, "little") for w in [0xd280000f, 0xd280002d, 0xb4000111, 0xcb1103ee, 0x8a0e022e, 0x36000050, 0xaa0e01ef, 0xd341fe10, 0xca0e0231, 0x17fffff9])
def placed(s, code, at):
    """What `loops.py` proves of those."""
    name = "amd64g_calculate_pdep" if code[at:].startswith(DEPOSIT) else "amd64g_calculate_pext"; r = helper(name, [s.get(AO[16], 64), s.get(AO[17], 64)])
    for k in (12, 13, 14, 16, 17): s.put(AO[k], z3.FreshConst(z3.BitVecSort(64), "left"))
    s.put(AO[15], r); return len(DEPOSIT if name[-1] == "p" else EXTRACT)
def divided(s, code, at):
    """What `loops.py` proves of that code, given that the upper half is less than the divisor. x86-64 stops where it isn't."""
    k = int.from_bytes(code[at + 44:at + 48], "little") >> 16 & 31; high, d = s.get(AO[2], 64), s.get(AO[k], 64); both = operate("Iop_DivModU128to64", [Concat(high, s.get(AO[0], 64)), d]); GIVEN.clear()
    s.put(AO[0], Extract(63, 0, both)); s.put(AO[2], Extract(127, 64, both))
    for name in [f"x{r}" for r in range(12, 18)] + ["cc_op", "cc_dep1", "cc_dep2", "cc_ndep"]: s.put(A.registers[name][0], z3.FreshConst(z3.BitVecSort(64), "left"))
# Where a run ends, and how each way got there.
IS_WHOLE = True; GIVEN = []; ALIGNED = []     # the last: what an atomic operation's address has to be
# For linked.py: what takes the place of the instructions at an address, if anything does, and whether a jump to a place that
# isn't known, or an instruction that stops the program, ends the run.
INSTEAD = FROM_TABLE = None; IS_LINKED = False
STOP = {RETURN}; WAYS = []
def run(arch, code, start, steps, at=0):
    global ARCH, CODE; ARCH, CODE = arch, code
    base = BASE; done, todo = [], [(base + at, start, 0)]; solver = z3.Solver(); solver.set("timeout", 3000)
    while todo:
        pc, s, n = todo.pop()
        if pc in STOP and n: s.pc = V(pc, 64); done.append(s); WAYS.append((pc, s)); continue
        if n > steps: raise Unknown("a loop that is too long")
        if INSTEAD:
            to = INSTEAD(pc, s)
            if to == "end": done.append(s); continue
            if to is not None: todo.append((to, s, n + 1)); continue
        if arch is A and IS_WHOLE and pc - base in places(code): divided(s, code, pc - base); todo.append((pc + 84, s, n + 1)); continue
        if arch is A and IS_WHOLE and code[pc - base:].startswith((EXTRACT, DEPOSIT)): todo.append((pc + placed(s, code, pc - base), s, n + 1)); continue
        block = pyvex.lift(code[pc - base:pc - base + 32], pc, arch, opt_level=0, cross_insn_opt=False, max_inst=1); env = block.tyenv; T = {}; WITHIN.clear()
        if IS_LINKED and (block.jumpkind in ("Ijk_NoDecode", "Ijk_SigILL", "Ijk_SigTRAP")) and is_stop(arch, code[pc - base:]): s.pc, s.trap = V(0, 64), True; done.append(s); continue
        if block.jumpkind in ("Ijk_NoDecode",) or "SigILL" in block.jumpkind: raise Unknown(f"pyvex has no model of {code[pc - base:][:8].hex()}")
        def ev(e):
            t = type(e).__name__
            if t == "RdTmp": return T[e.tmp]
            if t == "Const":
                w = size_of(e.con.type); v = e.con.value
                if isinstance(v, float): v = struct.unpack("<Q", struct.pack("<d", v))[0] if w == 64 else struct.unpack("<I", struct.pack("<f", v))[0]
                if e.con.type == "Ity_V128": v = sum(0xff << 8 * k for k in range(16) if v >> k & 1)
                if e.con.type == "Ity_V256": v = sum(0xff << 8 * k for k in range(32) if v >> k & 1)
                return V(int(v), w)
            if t == "Get": return s.get(e.offset, size_of(e.ty))
            if t == "Load": return s.load(ev(e.addr), size_of(e.ty))
            if t == "ITE": return If(ev(e.cond) == 1, ev(e.iftrue), ev(e.iffalse))
            if t in ("Unop", "Binop", "Triop", "Qop"): return operate(e.op, [ev(x) for x in e.args])
            if t == "CCall": r = helper(e.callee.name, [ev(x) for x in e.args]); return Extract(size_of(e.retty) - 1, 0, r)
            raise Unknown(t)
        for st in block.statements:
            t = type(st).__name__
            if t in ("IMark", "AbiHint", "NoOp", "MBE"): continue
            if t == "WrTmp":
                T[st.tmp] = simplify(ev(st.data)); e = st.data
                if arch is X and type(e).__name__ == "Binop" and re.fullmatch("Iop_(And|Add)(16|32|64)", e.op) and all(type(x).__name__ == "RdTmp" for x in e.args):
                    # `popcnt` is a row of such steps. Where they are just those, the count is put in another way.
                    a, b = (T[x.tmp] for x in e.args); w = a.size()
                    if "And" in e.op and z3.is_bv_value(b) and z3.eq(b, low_halves(w, 1)) and w >= 16: T.setdefault("bits", []).append(a)
                    elif "Add" in e.op and "bits" in T:
                        for v in T["bits"]:
                            if v.size() == w and z3.eq(simplify(pairwise(v, [k for k in (1, 2, 4, 8, 16, 32) if k < w])), T[st.tmp]): T[st.tmp] = simplify(population(v)); break
                while GIVEN: s.c = z3.And(s.c, GIVEN.pop())
            elif t == "Put": s.put(st.offset, ev(st.data))
            elif t == "Store": s.store(ev(st.addr), ev(st.data))
            elif t == "Exit":
                c = simplify(ev(st.guard) == 1); to = st.dst.value
                if st.jk != "Ijk_Boring":
                    # x86-64 stops here, and what comes after isn't its concern. ARM64's code may stop only where that did.
                    if "Sig" not in st.jk: raise Unknown(st.jk)
                    # An atomic operation of Rattle's is on an address that is a multiple of its size, so that is given here.
                    if arch is A and "BUS" in st.jk: ALIGNED.append(z3.Not(c))
                    if arch is A and "BUS" not in st.jk: o = s.copy(); o.c = z3.And(o.c, c); o.trap = True; done.append(o)
                    s.c = z3.And(s.c, z3.Not(c)); continue
                if z3.is_true(c): todo.append((to, s, n + 1)); break
                if not z3.is_false(c):
                    if solver.check(z3.And(s.c, c)) != z3.unsat: o = s.copy(); o.c = z3.And(o.c, c); todo.append((to, o, n + 1))
                    s.c = z3.And(s.c, z3.Not(c))
                    if solver.check(s.c) == z3.unsat: break
            elif t == "CAS":
                if st.oldHi != 0xffffffff: raise Unknown("a double CAS")
                w = env.sizeof(st.oldLo); at = ev(st.addr); old = s.load(at, w); T[st.oldLo] = old; ok = old == ev(st.expdLo); new = ev(st.dataLo)
                s.store(at, If(ok, new, old))
            elif t == "LLSC":
                if st.storedata is None: T[st.result] = s.load(ev(st.addr), env.sizeof(st.result))
                else: s.store(ev(st.addr), ev(st.storedata)); T[st.result] = V(1, 1)
            elif t == "LoadG":
                w = {"ILGop_Ident32": (32, 32, 0), "ILGop_Ident64": (64, 64, 0), "ILGop_8Uto32": (8, 32, 0)}[st.cvt]; T[st.dst] = If(ev(st.guard) == 1, ZeroExt(w[1] - w[0], s.load(ev(st.addr), w[0])), ev(st.alt))
            elif t == "Dirty":
                name = st.cee.name; a = [ev(x) for x in st.args if type(x).__name__ not in ("GSPTR", "VECRET")]
                raise Unknown(f"helper {name}")
            else: raise Unknown(t)
        else:
            to = simplify(ev(block.next))
            if block.jumpkind == "Ijk_NoDecode": raise Unknown("no model")
            if not z3.is_bv_value(to) and IS_LINKED:
                ways = TABLE(s, to)
                if ways is None: s.pc = to; done.append(s)
                else: todo += [(v, o, n + 1) for v, o in ways]
                continue
            if not z3.is_bv_value(to):
                # A jump through a table: follow each place that it can lead to.
                sub = z3.Solver(); sub.set("timeout", 5000); sub.add(s.c); seen = 0
                while sub.check() == z3.sat:
                    v = sub.model().eval(to, True); sub.add(to != v); o = s.copy(); o.c = z3.And(o.c, to == v); todo.append((v.as_long(), o, n + 1)); seen += 1
                    if seen > 8: raise Unknown("a jump to anywhere")
                continue
            if to.as_long() == RETURN and RETURN in STOP: done.append(s); WAYS.append((RETURN, s))
            else: todo.append((to.as_long(), s, n + 1))
            if len(done) + len(todo) > (400 if IS_LINKED else 40): raise Unknown("too many ways")
    return done
M0 = z3.Array("memory", z3.BitVecSort(64), z3.BitVecSort(8)); R0 = [z3.BitVec(n, 64) for n in NAMES]; X0 = [z3.BitVec(f"xmm{k}", 128) for k in range(16)]
def begin(arch):
    regs = collections.defaultdict(lambda: V(0, 256)); s = State(regs, M0, z3.BoolVal(True))
    if arch is X:
        for k, n in enumerate(NAMES): s.put(XO[n], R0[k] if n != "rsp" else V(STACK, 64))
        for k in range(16): s.put(XV[k], X0[k])
        s.put(X.registers["d"][0] if "d" in X.registers else X.registers["dflag"][0], V(1, 64))
    else:
        for k in range(16): s.put(AO[TO[k]], R0[k] if NAMES[k] != "rsp" else V(STACK, 64)); s.put(AV[k], X0[k])
        s.put(A.registers["xsp"][0], V(STACK - 0x40000, 64))
        # What the code finds in all the other registers must not matter.
        for k in range(31):
            if k not in TO: s.put(AO[k], z3.BitVec(f"left_x{k}", 64))
        for k in range(16, 32): s.put(AV[k], z3.BitVec(f"left_v{k}", 128))
    # Nor what the flags are.
    s.put(arch.registers["cc_dep1"][0], z3.BitVec(f"left_flags_{arch.name}", 64)); s.store(V(STACK, 64), V(RETURN, 64)); return s
def nan_equal(x, y, w): return join([If(z3.Or(p == q, z3.And(z3.fpIsNaN(fp(p)), z3.fpIsNaN(fp(q)))), V(0, 1), V(1, 1)) for p, q in zip(lanes(x, w), lanes(y, w))]) == 0
def alike(claim):
    """New names for the largest parts of 8 and 16 bits in the claim that two sides differ, one name for parts that are proved equal. If the
    claim with these names never holds, neither does the claim itself."""
    e = claim.arg(0) if z3.is_not(claim) else claim
    if e.num_args() != 2 or not z3.is_bv(e.arg(0)): return []
    def within(t, least):
        """The parts, each with the bits of the registers that it is made of."""
        out, todo, seen = [], [t], set()
        while todo:
            t = todo.pop()
            if t.get_id() in seen: continue
            seen.add(t.get_id())
            if least(t): out.append(t)
            else: todo += t.children()
        return out
    structure = (z3.Z3_OP_EXTRACT, z3.Z3_OP_CONCAT); part = lambda t: z3.is_bv(t) and t.size() in (8, 16) and t.num_args() and t.decl().kind() not in structure
    source = lambda t: tuple(sorted({x.sexpr() for x in within(t, lambda t: t.num_args() == 0 or t.decl().kind() == z3.Z3_OP_EXTRACT) if not z3.is_bv_value(x)}))
    sides = [[(source(t), t) for t in within(e.arg(k), part)] for k in (0, 1)]; names = {}
    for k, t in sides[0]:
        for k2, u in sides[1]:
            if k != k2 or t.size() != u.size() or u.get_id() in names: continue
            solver = z3.Solver(); solver.set("timeout", 5000); solver.add(t != u)
            if z3.eq(t, u) or solver.check() == z3.unsat:
                name = names[t.get_id()][1] if t.get_id() in names else z3.FreshConst(t.sort(), "part"); names[t.get_id()] = (t, name); names[u.get_id()] = (u, name)
    return list(names.values())
def second(solver, seconds):
    """Asks Bitwuzla, another solver, which is better at long arithmetic on bits."""
    import bitwuzla
    tm = bitwuzla.TermManager(); options = bitwuzla.Options(); options.set(bitwuzla.Option.TIME_LIMIT_PER, seconds * 1000)
    parser = bitwuzla.Parser(tm, options); text = "\n".join(l for l in solver.to_smt2().splitlines() if not l.startswith("(check-sat") and not l.startswith("(set-info"))
    text = re.sub(r"\b(bv[us](?:div|rem|mod))_i\b", r"\1", text)
    if "fp.to_ieee_bv" in text: return "unknown"     # which it doesn't know
    parser.parse(text, True, False); return {bitwuzla.Result.SAT: "sat", bitwuzla.Result.UNSAT: "unsat"}.get(parser.bitwuzla().check_sat(), "unknown")
def prove(name, kind, x86, arm, seconds):
    steps = 400 if re.search("pdep|pext", name) else 60
    xs, as_ = run(X, x86, begin(X), steps), run(A, arm, begin(A), steps)
    if not xs or not as_: raise Unknown("no way through")
    addr = z3.BitVec("any_address", 64)
    for x in xs:
        for a in as_:
            both = z3.And(x.c, a.c); differs = [z3.BoolVal(True)] if a.trap else []; what = ["a stop"] if a.trap else []
            for k, n in enumerate(NAMES):
                differs.append(x.get(XO[n], 64) != a.get(AO[TO[k]], 64)); what.append(n)
            for k in range(16):
                p, q = x.get(XV[k], 128), a.get(AV[k], 128)
                if kind in "se": p, q = Extract(31, 0, p), Extract(31, 0, q)
                if kind in "dt": p, q = Extract(63, 0, p), Extract(63, 0, q)
                if kind == "w" and k == 15: continue
                if z3.eq(simplify(p), simplify(q)): continue
                differs.append(p != q if kind in "0w" else z3.Not(nan_equal(p, q, 32 if kind in "seSE" else 64))); what.append(f"xmm{k}")
            if not z3.eq(x.m, a.m): differs.append(z3.Select(x.m, addr) != z3.Select(a.m, addr)); what.append("memory")
            for d, w in zip(differs, what):
                d = simplify(d)
                if z3.is_false(d): continue
                names = alike(d)
                if names:
                    solver = z3.Solver(); solver.set("timeout", 5000); solver.add(z3.substitute(d, *names))
                    if solver.check() == z3.unsat or second(solver, 10) == "unsat": continue
                solver = z3.Solver(); solver.set("timeout", min(seconds, 20) * 1000); solver.add(both, d); r = solver.check()
                if r == z3.sat: return "WRONG", f"in {w} of {len(xs)}x{len(as_)} ways: " + str([(v, hex(solver.model()[v].as_long())) for v in solver.model().decls() if z3.is_bv_value(solver.model()[v])][:12])
                if r != z3.unsat: r = second(solver, seconds)
                if r == "sat": return "WRONG", f"in {w}, says Bitwuzla"
                if r not in ("unsat", z3.unsat): raise Unknown("both solvers ran out of time")
    return "PROVED", ""
def read(path):
    f = open(path, "rb").read(); n = struct.unpack_from("<I", f)[0]; at = 4; out = []
    for _ in range(n):
        s = struct.unpack_from("<I", f, at)[0]; code = f[at + 4:at + 4 + s]; at += 4 + s; s = struct.unpack_from("<I", f, at)[0]; out.append((f[at + 4:at + 4 + s].decode(), code)); at += 4 + s
    return out
if __name__ == "__main__":
    part, parts = map(int, (sys.argv[3] if len(sys.argv) > 3 else "0/1").split("/")); seconds = int(sys.argv[4]) if len(sys.argv) > 4 else 20
    only = sys.argv[5] if len(sys.argv) > 5 else ""
    for k, ((name, x86), (_, arm)) in enumerate(zip(read(sys.argv[1]), read(sys.argv[2]))):
        if k % parts != part or only and not re.search(only, name): continue
        began = time.time()
        try: r, why = prove(name[1:], name[0], x86, arm, seconds)
        except Unknown as e: r, why = "UNKNOWN", str(e)
        except (z3.Z3Exception, KeyError, TypeError, IndexError, RecursionError, pyvex.errors.PyVEXError) as e: r, why = "UNKNOWN", f"{type(e).__name__} {e}"[:150]
        print(r, name[1:], why, f"{time.time() - began:.1f}s", x86.hex() if r == "WRONG" else "", flush=True)
