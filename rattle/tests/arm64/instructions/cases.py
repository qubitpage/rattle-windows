# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""Writes short runs of the x86-64 instructions that the compiler's generators use, encoded as those do.
   cases.py OUT [SEED [COUNT]]       a file of: how many, then for each its size, its bytes and its name's size and name
A name's first letter says what its xmm registers hold: anything (0), one single (s) or double (d), four singles (S) or two
doubles (D), or the same with results of the other kind (e and E for d and D, t and T for s and S), or that it uses ymm15 (w). Of s and d only the low part counts, and every NaN counts as the same."""
import random, struct, sys
out, seed, count = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1, int(sys.argv[3]) if len(sys.argv) > 3 else 40
R = random.Random(seed)
rax, rcx, rdx, rbx, rsp, rbp, rsi, rdi = range(8)
FREE = [0, 1, 2, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]    # rbx and rbp point into the buffer
def b(*x): return bytes(v & 255 for v in x)
def i32(n): return struct.pack("<i", n)
def rex(w, r, x, m, force=False):
    v = 0x40 | w << 3 | (r >> 3) << 2 | (x >> 3) << 1 | m >> 3
    return b(v) if v != 0x40 or force else b""
def reg(r, m): return b(0xC0 | (r & 7) << 3 | m & 7)
def mem(r, a):
    base, off = a; low = base & 7
    if off == 0 and low != 5: mode, tail = 0, b""
    elif -128 <= off < 128: mode, tail = 1, b(off)
    else: mode, tail = 2, i32(off)
    return b(mode << 6 | (r & 7) << 3 | low) + (b(0x24) if low == 4 else b"") + tail
def imm(n): return -128 <= n < 128
def mov(d, s): return rex(1, d, 0, s) + b(0x8B) + reg(d, s)
def movi(d, n): return rex(1, 0, 0, d) + b(0xB8 | d & 7) + struct.pack("<Q", n & (1 << 64) - 1)
def movs(d, n): return rex(1, 0, 0, d) + b(0xC7) + reg(0, d) + i32(n)
def movu(d, n): return rex(0, 0, 0, d) + b(0xB8 | d & 7) + struct.pack("<I", n)
def load(d, w, a):
    r = a[0]
    if w == 8: return rex(1, d, 0, r) + b(0x8B) + mem(d, a)
    if w == 4: return rex(0, d, 0, r) + b(0x8B) + mem(d, a)
    return rex(0, d, 0, r) + b(0x0F, 0xB6 if w == 1 else 0xB7) + mem(d, a)
def store(w, a, s):
    return (b(0x66) if w == 2 else b"") + rex(w == 8, s, 0, a[0], w == 1) + b(0x88 if w == 1 else 0x89) + mem(s, a)
def lea(d, a): return rex(1, d, 0, a[0]) + b(0x8D) + mem(d, a)
def leawide(d, n): return rex(1, d, d, 0) + b(0x8D, (d & 7) << 3 | 4, (d & 7) << 3 | 5) + i32(n)
def zext(r, w): return rex(0, r, 0, r) + b(0x8B) + reg(r, r) if w == 4 else rex(0, r, 0, r, True) + b(0x0F, 0xB6 if w == 1 else 0xB7) + reg(r, r)
def sext(r, w): return rex(1, r, 0, r) + (b(0x63) if w == 4 else b(0x0F, 0xBE if w == 1 else 0xBF)) + reg(r, r)
def alu(op, d, s): return rex(1, d, 0, s) + b(op << 3 | 3) + reg(d, s)
def alum(op, d, a): return rex(1, d, 0, a[0]) + b(op << 3 | 3) + mem(d, a)
def alui(op, d, n): return rex(1, 0, 0, d) + (b(0x83) + reg(op, d) + b(n) if imm(n) else b(0x81) + reg(op, d) + i32(n))
def imul(d, s): return rex(1, d, 0, s) + b(0x0F, 0xAF) + reg(d, s)
def imulm(d, a): return rex(1, d, 0, a[0]) + b(0x0F, 0xAF) + mem(d, a)
def imuli(d, n): return rex(1, d, 0, d) + (b(0x6B) + reg(d, d) + b(n) if imm(n) else b(0x69) + reg(d, d) + i32(n))
cqo = b(0x48, 0x99)
def f7(op, r): return rex(1, 0, 0, r) + b(0xF7) + reg(op, r)
def shift(op, r): return rex(1, 0, 0, r) + b(0xD3) + reg(op, r)
def shifti(op, r, n): return rex(1, 0, 0, r) + b(0xC1) + reg(op, r) + b(n)
def setc(c, r): return rex(0, 0, 0, r, True) + b(0x0F, 0x90 | c) + reg(0, r)
def cmov(c, d, s): return rex(1, d, 0, s) + b(0x0F, 0x40 | c) + reg(d, s)
def bits(op, d, s): return b(0xF3) + rex(1, d, 0, s) + b(0x0F, [0xB8, 0xBD, 0xBC][op]) + reg(d, s)
def locked(op, w, a, r):
    p = (b(0x66) if w == 2 else b"") + rex(w == 8, r, 0, a[0], w == 1)
    if op == 0: return p + b(0x86 if w == 1 else 0x87) + mem(r, a)
    return b(0xF0) + p + b(0x0F, {1: 0xC0, 2: 0xB0}[op] | (w != 1)) + mem(r, a)
def toxmm(x, r): return b(0x66) + rex(1, x, 0, r) + b(0x0F, 0x6E) + reg(x, r)
def fromxmm(dbl, r, x): return b(0x66) + rex(dbl, x, 0, r) + b(0x0F, 0x7E) + reg(x, r)
def sse(dbl, op, x, y, w=0): return b(0xF2 if dbl else 0xF3) + rex(w, x, 0, y) + b(0x0F, op) + reg(x, y)
def ucomis(dbl, x, y): return (b(0x66) if dbl else b"") + b(0x0F, 0x2E) + reg(x, y)
def rounds(how, dbl, x, y): return b(0x66, 0x0F, 0x3A, 0x0B if dbl else 0x0A) + reg(x, y) + b(8 | how)
def vex3(r, m, mp, w, v, pp, l): return b(0xC4, ((r >> 3 ^ 1) << 7) | 0x40 | ((m >> 3 ^ 1) << 5) | mp, w << 7 | (v ^ 15) << 3 | l << 2 | pp)
def rorx(r, n): return vex3(r, r, 3, 1, 0, 3, 0) + b(0xF0) + reg(r, r) + b(n)
def fma(dbl, s, x, y): return vex3(s, y, 2, dbl, x, 1, 0) + b(0xB9) + reg(s, y)
def wide(op, a, mp=1, v=0, pp=0): return vex3(15, a[0], mp, 0, v, pp, 1) + b(op) + mem(15, a)
def signs(r): return vex3(r, 15, 1, 0, 0, 1, 1) + b(0x50) + reg(r, 15)
def spread(x): return vex3(15, x, 2, 0, 0, 1, 1) + b(0x59) + reg(15, x)
def jcc(c, n): return b(0x0F, 0x80 | c) + i32(n)
def jmp(n): return b(0xE9) + i32(n)
CONDITIONS = [2, 3, 4, 5, 6, 7, 12, 13, 14, 15]
cases = []
def case(name, *parts, kind="0"): cases.append((kind + name, b"".join(parts) + b(0xC3)))
plain = case
def pick(*no): return R.choice([r for r in FREE if r not in no])
def number(): return R.choice([0, 1, -1, 7, 127, -128, 128, 4095, 4096, 65535, -65536, 2**31 - 1, -2**31, R.randrange(-2**31, 2**31), R.randrange(-300, 300)])
def big(): return R.choice([0, 1, 2**63, 2**64 - 1, 2**63 - 1, 0xFFFF, 0xFFFF0000, 0xFFFFFFFF0000FFFF, R.getrandbits(64), R.getrandbits(32)])
def addr(w=8): return (R.choice([rbx, rbp]), R.choice([0, w, -w, 1, -3, 120, 127, -128, 128, 256, -256, 255, 260, 1000, -1000, R.randrange(-1000, 1000)]))
def even(w): return (R.choice([rbx, rbp]), w * R.randrange(-1000 // w, 1000 // w))
def see(*no):
    """What each condition says, in registers that the flags didn't come from."""
    free = [r for r in FREE if r not in no]; R.shuffle(free)
    return b"".join(setc(c, r) for c, r in zip(R.sample(CONDITIONS, 6), free))
for k in range(count):
    d, s = pick(), pick()
    case("mov", mov(d, s)); case("movabs", movi(d, big())); case("movs", movs(d, number())); case("movu", movu(d, R.getrandbits(32)))
    for w in (1, 2, 4, 8): case(f"load{w}", load(d, w, addr(w))); case(f"store{w}", store(w, addr(w), s)); case(f"storeload{w}", store(w, (rbx, 40), s), load(d, 8, (rbx, 40)))
    a = addr(); case("lea", lea(d, a)); case("leawide", leawide(d, number()))
    for w in (1, 2, 4): case(f"zext{w}", zext(d, w)); case(f"sext{w}", sext(d, w))
    for op, n in enumerate(["add", "or", "adc", "sbb", "and", "sub", "xor", "cmp"]):
        first = R.choice([alu(0, pick(), pick()), alu(5, pick(), pick()), alui(0, pick(), number()), alu(7, pick(), pick())]) if op in (2, 3) else b""
        case(n, first, alu(op, d, s), see()); case(n + "-mem", first, alum(op, d, addr()), see()); case(n + "-imm", first, alui(op, d, number()), see()); case(n + "-self", first, alu(op, d, d), see())
        case(n + "-silent", first, alu(op, d, s))
    e = pick(d); case("add-adc-adc", alu(0, d, s), alu(2, e, s), alu(2, s, e), see()); case("sub-sbb-sbb", alu(5, d, s), alu(3, e, s), alu(3, s, e), see())
    c = R.choice(CONDITIONS); case("cmp-mov-sbb", alu(7, d, s), mov(pick(d), s), load(pick(d), 4, addr()), alui(3, d, number()), see())
    case(f"cmov{c}", R.choice([alu(7, d, s), alu(0, d, s), alui(4, d, 255), alu(6, d, s)]), cmov(c, pick(), pick()))
    case(f"jump{c}", R.choice([alu(7, d, s), alu(0, d, s), alui(4, d, 1), alui(1, d, 0), alu(5, d, s)]), jcc(c, 10), movi(pick(), big()), alu(0, d, s))
    x = movi(pick(), big()); case("jump", jmp(len(x)), x, movs(pick(), 5))
    case("imul", imul(d, s)); case("imul-mem", imulm(d, addr())); case("imul-imm", imuli(d, number())); case("cqo", cqo)
    r = pick(rax, rdx); case("mul", f7(4, r)); case("mul-rdx", f7(4, rdx)); case("mul-rax", f7(4, rax))
    case("div", alui(1, r, 1), movs(rdx, 0), f7(6, r)); case("div-wide", alui(1, r, 1), movs(rdx, 0), f7(6, r), movi(rax, big()), f7(6, r))
    case("div-wide-big", movi(r, R.choice([2**63, 2**64 - 1, 2**63 + 1, R.getrandbits(63) | 2**63])), movs(rdx, 0), f7(6, r), movi(rax, big()), f7(6, r))
    case("idiv", alui(1, r, 1), shifti(7, rax, 1), cqo, f7(7, r))
    for op in (4, 5, 7): case(f"shift{op}", shift(op, d)); case(f"shift{op}-imm", shifti(op, d, R.choice([0, 1, 31, 32, 63, R.randrange(64)])))
    case("rorx", alu(7, d, s), rorx(d, R.choice([1, 31, 32, 63, R.randrange(1, 64)])), see(d))
    for op in range(3): case(["popcnt", "lzcnt", "tzcnt"][op], bits(op, d, s)); case("bits-zero", movs(s, 0), bits(op, d, s))
    for w in (1, 2, 4, 8):
        case(f"xchg{w}", locked(0, w, even(w), d)); case(f"xadd{w}", locked(1, w, even(w), d))
        a = even(w); case(f"cas{w}-miss", locked(2, w, a, d), setc(4, pick(rax)), setc(5, pick(rax)))
        e = pick(rax); case(f"cas{w}-hit", movi(rax, big()), store(w, a, rax), locked(2, w, a, e), setc(4, pick(rax)))
        case(f"cas{w}-jump", R.choice([b"", load(rax, w, a)]), locked(2, w, a, e), jcc(R.choice([4, 5]), 10), movi(pick(rax), big()))
    x, y, z = R.randrange(8), R.randrange(8), R.randrange(8)
    case("toxmm", toxmm(x, d)); case("spread", spread(x), wide(0x11, (rbx, 64)), kind="w")
    for dbl in (0, 1):
        t = "d" if dbl else "s"; case = lambda name, *parts: plain(name, *parts, kind=t)
        for op, n in ((0x58, "add"), (0x5C, "sub"), (0x59, "mul"), (0x5E, "div"), (0x51, "sqrt")): case(n + t, sse(dbl, op, x, y))
        for how in range(4): case(f"round{how}{t}", rounds(how, dbl, x, y))
        case("fma" + t, fma(dbl, x, y, z)); case("int-to-" + t, sse(dbl, 0x2A, x, d, 1)); case(t + "-to-int", sse(dbl, 0x2C, d, y, 1)); plain("widen" + t, sse(dbl, 0x5A, x, y), kind="e" if dbl else "t")
        case("compare" + t, ucomis(dbl, x, y), *[setc(c, r) for c, r in zip([2, 3, 4, 5, 6, 7, 10, 11], R.sample(FREE, 8))])
        case("compare-same" + t, ucomis(dbl, x, x), *[setc(c, r) for c, r in zip([2, 3, 4, 5, 6, 7, 10, 11], R.sample(FREE, 8))])
        c = R.choice([2, 3, 4, 5, 6, 7, 10, 11]); case(f"compare-cmov{c}{t}", ucomis(dbl, x, y), cmov(c, d, s)); case(f"compare-jump{c}{t}", ucomis(dbl, x, y), jcc(c, 10), movi(d, big()))
    case = plain
    case("wide", wide(0x10, addr(32)), wide(0x11, addr(32)), kind="w"); case("equal-wide", wide(0x10, (rbx, 64)), wide(0x11, (rbx, 128)), store(1, (rbx, 128 + R.randrange(40)), s), wide(0x29, (rbx, 128), 2, 15, 1), signs(d), kind="w")
    case("signs", wide(0x10, addr(32)), signs(d), b(0xC5, 0xF8, 0x77), kind="w")
# What the quick generator adds. `op` is its `Encoder::op`: a width, a prefix with 0F and an opcode, a register, and a
# register or a place in memory.
def isreg(m): return not isinstance(m, tuple)
def op(w, code, r, m):
    base, index = (m, 0) if isreg(m) else (m[0], m[1] if m[1] is not None else 4)
    out = b(0x66) if w == 2 else b""
    if code >> 16: out += b(code >> 16)
    v = (w == 8) << 3 | (r >> 3) << 2 | (index >> 3) << 1 | base >> 3
    if v or w == 1 and (r >= 4 or isreg(m) and m >= 4): out += b(0x40 | v)
    if code >> 8 & 1: out += b(0x0F)
    return out + b(code & 255) + modrm(r, m)
def modrm(r, m):
    if isreg(m): return reg(r, m)
    base, index, scale, off = m
    mode, tail = (0, b"") if off == 0 and base & 7 != 5 else (1, b(off)) if imm(off) else (2, i32(off))
    if index is None and base & 7 != 4: return b(mode << 6 | (r & 7) << 3 | base & 7) + tail
    return b(mode << 6 | (r & 7) << 3 | 4, scale << 6 | ((4 if index is None else index) & 7) << 3 | base & 7) + tail
def alu_to(o, w, m, n):
    if w == 1: return op(4 if not isreg(m) or m < 4 else 1, 0x80, o, m) + b(n)
    return op(w, 0x83, o, m) + b(n) if imm(n) else op(w, 0x81, o, m) + i32(n)
def shiftx(o, w, d, m, c):
    base = m if isreg(m) else m[0]
    return b(0xC4, 0xE2 - (d >> 3) * 128 - (base >> 3) * 32, (w == 8) << 7 | (15 - c) << 3 | {4: 1, 7: 2, 5: 3}[o], 0xF7) + modrm(d, m)
def bswap(w, r): v = (w == 8) << 3 | r >> 3; return (b(0x40 | v) if v else b"") + b(0x0F, 0xC8 | r & 7)
def push(r): return (b(0x41) if r > 7 else b"") + b(0x50 | r & 7)
def pop(r): return (b(0x41) if r > 7 else b"") + b(0x58 | r & 7)
def scalar(dbl): return 0xF20100 if dbl else 0xF30100
def three(code, dbl, d, l, m):
    base = m if isreg(m) else m[0]; last = (15 - l) << 3 | 2 | dbl
    return (b(0xC5, 0x80 - (d >> 3) * 128 + last) if base < 8 else b(0xC4, 0xC1 - (d >> 3) * 128, last)) + b(code) + modrm(d, m)
def fma2(code, dbl, d, l, m):
    base = m if isreg(m) else m[0]
    return b(0xC4, 0xE2 - (d >> 3) * 128 - (base >> 3) * 32, dbl << 7 | (15 - l) << 3 | 1, code) + modrm(d, m)
def vex(pp, code, w, d, l, m, tail=b""):
    """The shortest form, as the general encoder writes it."""
    where = {0x0F: 1, 0x38: 2, 0x3A: 3}[code >> 8]; last = (15 - l) << 3 | pp
    if where == 1 and not w and m < 8: return b(0xC5, (d >> 3 ^ 1) << 7 | last, code) + reg(d, m) + tail
    return b(0xC4, (d >> 3 ^ 1) << 7 | 0x40 | (m >> 3 ^ 1) << 5 | where, w << 7 | last, code) + reg(d, m) + tail
def short(c, n): return b(0x70 | c, n)
SIGNED = CONDITIONS + [0, 1, 8, 9]
def see2(conditions, *no):
    free = [r for r in FREE if r not in no]; R.shuffle(free); R.shuffle(conditions)
    return b"".join(op(1, 0x190 + c, 0, r) for c, r in zip(conditions[:7], free))
def place(w=1):
    """A place in the buffer: with an index in a register that this sets, or without."""
    base, index = R.choice([(rbx, rbp), (rbp, rbx)])[0], R.choice([None, pick(), pick()])
    if index is None: a = addr(w); return b"", (a[0], None, 0, a[1])
    scale = R.randrange(4); n = R.randrange(-60, 60)
    return movs(index, n), (base, index, scale, R.choice([0, 0, 1, -8, 100, -300, 500, 7]))
def either(w, r):
    """A register or a place."""
    return (b"", r) if R.random() < 0.5 else place(w)
LANES = {1: {  # with the prefix 66
    **{k: "0" for k in (0x0FFC, 0x0FFD, 0x0FFE, 0x0FD4, 0x0FF8, 0x0FF9, 0x0FFA, 0x0FFB, 0x0FD5, 0x3840, 0x0F74, 0x0F75, 0x0F76, 0x3829, 0x0F64, 0x0F65, 0x0F66, 0x3837,
        0x3838, 0x0FEA, 0x3839, 0x383C, 0x0FEE, 0x383D, 0x0FDA, 0x383A, 0x383B, 0x0FDE, 0x383E, 0x383F, 0x0F60, 0x0F61, 0x0F62, 0x0F6C, 0x0F68, 0x0F69, 0x0F6A, 0x0F6D,
        0x0FDC, 0x0FDD, 0x0FD8, 0x0FD9, 0x0FEC, 0x0FED, 0x0FE8, 0x0FE9, 0x3800, 0x0F63, 0x0F6B, 0x0F67, 0x382B, 0x0FF4, 0x3828, 0x0FE4, 0x0FE5, 0x0FF6,
        0x0FF1, 0x0FF2, 0x0FF3, 0x0FD1, 0x0FD2, 0x0FD3, 0x0FE1, 0x0FE2, 0x3845, 0x3846, 0x3847, 0x13845, 0x13847)},
    **{k: "D" for k in (0x0F58, 0x0F59, 0x0F5C, 0x0F5D, 0x0F5E, 0x0F5F)}},
    0: {**{k: "0" for k in (0x0F54, 0x0F55, 0x0F56, 0x0F57)}, **{k: "S" for k in (0x0F58, 0x0F59, 0x0F5C, 0x0F5D, 0x0F5E, 0x0F5F)}}}
ONE = [(1, 0x381C, "0", b""), (1, 0x381D, "0", b""), (1, 0x381E, "0", b""), (1, 0x3820, "0", b""), (1, 0x3823, "0", b""), (1, 0x3825, "0", b""), (1, 0x3878, "0", b""), (1, 0x3879, "0", b""),
    (1, 0x3858, "0", b""), (1, 0x3859, "0", b""), (0, 0x0F51, "S", b""), (1, 0x0F51, "D", b""), (0, 0x0F5B, "S", b""), (2, 0x0F5B, "S", b""), (2, 0x0FE6, "D", b""), (1, 0x0FE6, "D", b""),
    (1, 0x0F5A, "Ds", b""), (0, 0x0F5A, "Sd", b"")] + [(1, 0x3A08 + k, "SD"[k], b(n)) for k in (0, 1) for n in (8, 9, 10, 11)]
for k in range(count):
    d, s, e = pick(), pick(), pick()
    for w in (4, 8):
        q = f"q{w}-"
        for o, n in enumerate(["add", "or", "adc", "sbb", "and", "sub", "xor", "cmp"]):
            before = R.choice([alu(0, pick(), pick()), op(4, 0x03, pick(), pick()), op(8, 0x2B, pick(), pick()), op(4, 0x3B, pick(), pick())]) if o in (2, 3) else b""
            set_up, m = either(w, s); look = see2(SIGNED, d) if R.random() < 0.7 else b""
            case(q + n, before, set_up, op(w, o * 8 + 3, d, m), look); case(q + n + "-number", before, alu_to(o, w, d, number()), look)
            set_up, m = place(w); case(q + n + "-to", before, set_up, alu_to(o, w, m, number()), see2(SIGNED))
        case(q + "own", alu_to(4, w, d, 255), op(w, 0x33, e, e), see2([4, 5]) if R.random() < .5 else b"")
        case(q + "mov", op(w, 0x8B, d, either(w, s)[1] if False else s)); set_up, m = place(w); case(q + "load", set_up, op(w, 0x8B, d, m)); case(q + "store", set_up, op(w, 0x89, s, m)); case(q + "store-number", set_up, op(w, 0xC7, 0, m) + i32(number()))
        set_up, m = place(w); case(q + "lea", set_up, op(w, 0x8D, d, m)); case(q + "lea-any", op(w, 0x8D, d, (s, e, R.randrange(4), number())))
        case(q + "test", op(w, 0x85, d, d), see2(SIGNED)); case(q + "test-two", op(w, 0x85, d, s), see2(SIGNED))
        for o in (0, 4, 5, 7): n = R.choice([1, 3, 8 * w - 1, R.randrange(1, 8 * w)]); case(q + f"shift{o}", op(w, 0xC1, o, d) + b(n), see2([4, 5, 8, 9]) if o and R.random() < .7 else b"")
        for o in (4, 5, 7): set_up, m = place(w) if R.random() < .4 else (b"", s); case(q + f"shiftx{o}", set_up, op(w, 0x3B, d, e), shiftx(o, w, d, (m[0], None, 0, 24) if not isreg(m) else m, pick()), see2(SIGNED))
        for o in (0, 4, 5, 7): case(q + f"shift-cl{o}", op(w, 0xD3, o, d))
        set_up, m = either(w, s); case(q + "imul", set_up, op(w, 0x1AF, d, m), see2([0, 1]) if R.random() < .7 else b"")
        n = number(); case(q + "imul-by", set_up, op(w, 0x6B, d, m) + b(n) if imm(n) else op(w, 0x69, d, m) + i32(n), see2([0, 1]) if R.random() < .7 else b"")
        case(q + "imul-close", movs(d, R.choice([2, 3, -1, 65536])), op(w, 0xC1, 7, s) + b(R.choice([1, 2, 15, 16, 17])), op(w, 0x1AF, d, s), see2([0, 1]))
        for o in (4, 5): case(q + f"wide{o}", set_up, op(w, 0xF7, o, m), see2([0, 1, 2, 3], 0, 2) if R.random() < .7 else b"")
        r = pick(0, 2); case(q + "div", alu_to(1, w, r, 1), op(4, 0x33, 2, 2), op(w, 0xF7, 6, r))
        case(q + "div-wide", alu_to(1, w, r, 1), op(4, 0x33, 2, 2), op(w, 0xF7, 6, r), movi(0, big()), op(w, 0xF7, 6, r))
        case(q + "swap", bswap(w, d)); case(q + "store-pop", push(s), push(d), pop(s), pop(e))
        for o in (0xB8, 0xBC, 0xBD): set_up, m = either(w, s); case(q + f"bits{o:x}", set_up, op(w, 0xF30100 + o, d, m))
        case(q + "bits-zero", movs(s, 0), op(w, 0xF30100 + R.choice([0xB8, 0xBC, 0xBD]), d, s))
    r = pick(0, 2); case("q4-idiv", movs(r, R.choice([7, -3, 1000, 65537])), op(4, 0xF7, 5, r), alu_to(1, 4, r, 1), op(4, 0xF7, 5, s), movs(r, R.choice([2**31 - 1, -2**31])), movs(2, R.choice([0, 5, 1000])), op(4, 0xF7, 7, r))
    for o in (0, 1, 4, 5, 6, 7):
        case(f"q1-alu{o}", alu_to(o, 1, d, R.randrange(-128, 128)), see2(SIGNED, d)); set_up, m = place(); case(f"q1-alu{o}-to", set_up, alu_to(o, 1, m, R.choice([0, 1, -1, 127, -128, 5])), see2(SIGNED))
    case("q1-test", op(1, 0x84, d, d), see2(SIGNED)); set_up, m = place(); case("q1-store", set_up, op(1, 0x88, s, m)); case("q1-store-number", set_up, op(4, 0xC6, 0, m) + b(R.randrange(256)))
    for w in (1, 2):
        case(f"zext{w}-two", op(w if w == 1 else 4, 0x1B5 + w, d, s)); case(f"sext{w}-two", op(8, 0x1BD + w, d, s)); set_up, m = place(w)
        case(f"zext{w}-load", set_up, op(4, 0x1B5 + w, d, m)); case(f"sext{w}-load", set_up, op(8, 0x1BD + w, d, m)); case(f"store{w}-index", set_up, op(w, 0x88 + (w > 1), s, m))
    set_up, m = place(4); case("sext4-load", set_up, op(8, 0x63, d, m)); case("sext4-two", op(8, 0x63, d, s)); case("exchange", op(8, 0x87, d, s))
    for c in SIGNED:
        set_up, m = either(8, s); case(f"q-cmov{c}", op(R.choice([4, 8]), R.choice([0x3B, 0x2B, 0x03, 0x23]), pick(), pick()), set_up, op(8, 0x140 + c, d, m))
        case(f"q-jump{c}", op(R.choice([4, 8]), R.choice([0x3B, 0x2B, 0x03, 0x23]), pick(), pick()), short(c, 10), movi(pick(), big()))
    # Flags that are read after a jump, and where two ways meet.
    c1, c2, c3 = R.sample(CONDITIONS, 3); x1, x2 = movs(e, 11), movs(e, 22)
    tail = short(c3, 7) + x2 + see2(CONDITIONS)
    case("flags-far", op(8, 0x3B, d, s), short(c1, len(x1) + 2), x1, b(0xEB, 0), short(c2, 7), x1, tail)
    case("flags-meet", op(8, 0x85, d, d), short(R.choice([4, 5]), len(op(8, 0x3B, d, s)) + 2), op(8, 0x3B, d, s), b(0xEB, len(op(8, 0x3B, s, d))), op(8, 0x3B, s, d), see2(CONDITIONS))
    case("flags-kept", op(4, 0x3B, d, s), op(8, 0x8B, pick(), (rbx, None, 0, 8)), op(8, 0x8D, e, (e, e, 1, 5000)), bswap(8, pick()), short(c1, 7), x1, op(8, 0x140 + c2, pick(), pick()))
    # A table of four jumps.
    n = R.randrange(4); ends = [movs(e, 100 + j) for j in range(4)]; body = b""; entries = b""
    for j in range(4): entries += b(0xE9) + i32(20 - 5 * (j + 1) + j * 12); body += ends[j] + b(0xE9) + i32((3 - j) * 12)
    case("table", movs(0, n), op(8, 0x8D, 0, (0, 0, 2, 0)), b(0x4C, 0x8D, 0x1D, 5, 0, 0, 0), op(8, 0x03, 0, 11), b(0xFF, 0xE0), entries, body, movs(0, 0), movs(11, 0))
    x, y, z = (R.randrange(16) for _ in range(3))
    for t, dbl in (("s", 0), ("d", 1)):
        w = 8 if dbl else 4
        for code in (0x58, 0x59, 0x5C, 0x5E): set_up, m = either(w, y); case(f"q{t}-{code:x}", set_up, op(4, scalar(dbl) + code, x, m), kind=t); m = y if R.random() < .5 else (rbx, None, 0, 40); case(f"q{t}-three{code:x}", three(code, dbl, x, y, m), kind=t)
        set_up, m = either(w, y); case(f"q{t}-sqrt", set_up, op(4, scalar(dbl) + 0x51, x, m), kind=t); case(f"q{t}-convert", set_up, op(4, scalar(dbl) + 0x5A, x, m), kind="te"[dbl])
        case(f"q{t}-compare", set_up, op(2 if dbl else 4, 0x12E, x, m), see2([2, 3, 4, 5, 6, 7, 10, 11]), kind=t); case(f"q{t}-compare-borrow", op(2 if dbl else 4, 0x12E, x, y), op(8, R.choice([0x1B, 0x13]), d, s), see2(SIGNED), kind=t)
        case(f"q{t}-to-int", set_up, op(8, scalar(dbl) + 0x2C, d, m), kind=t); case(f"q{t}-to-int-flags", op(8, 0x3B, d, s), op(8, scalar(dbl) + 0x2C, d, y), see2(CONDITIONS, d), kind=t)
        case(f"q{t}-round", b(0x66) + (b(0x45) if x > 7 else b"") + b(0x0F, 0x3A, 0x0A + dbl) + reg(x, x) + b(8 | R.randrange(4)), kind=t)
        m = y if R.random() < .5 else (rbp, None, 0, 48); case(f"q{t}-fma", fma2(0xB9, dbl, x, z, m), kind=t); case(f"q{t}-fma-lanes", fma2(0xB8, dbl, x, z, m), kind=t.upper())
        set_up, m = place(w); case(f"q{t}-load", set_up, op(4, scalar(dbl) + 0x10, x, m)); case(f"q{t}-store", set_up, op(4, scalar(dbl) + 0x11, x, m)); set_up, m = either(8, s); case(f"q{t}-from-int", set_up, op(8, scalar(dbl) + 0x2A, x, m), kind=t)
        case(f"q{t}-to-xmm", op(w, 0x66016E, x, s)); case(f"q{t}-from-xmm", op(w, 0x66017E, x, d))
        case(f"q{t}-spread", (b(0x48) if dbl else b"") + b(0xB8) + (struct.pack("<Q", big()) if dbl else struct.pack("<I", R.getrandbits(32))) + b(0xC4, 0xE2 if x < 8 else 0x62, 0x79, 0x59 if dbl else 0x58, (x & 7) << 3 | 5, 247 - w, 255, 255, 255))
        for n in (0, 1, 2, 4): case(f"q{t}-lanes-c2-{n}", vex(dbl, 0x0FC2, 0, x, y, z, b(n)), kind=t.upper())
    set_up, m = place(16); case("q-load16", set_up, op(4, 0x110, x, m)); case("q-store16", set_up, op(4, 0x111, x, m)); case("q-move16", op(4, 0x128, x, y)); case("q-clear", op(4, 0x157, x, x))
    case("q-shuffle", op(4, 0x660170, x, y) + b(R.randrange(256))); case("q-align", vex(1, 0x3A0F, 0, x, y, z, b(R.choice([0, 1, 8, 15, 16, 17, 31, 32, 40]))))
    for w, code in ((1, 0x6601D7), (4, 0x150), (8, 0x660150)): case(f"q-signs{w}", op(4, code, d, y))
    for code, group in ((0x0F71, 2), (0x0F72, 4), (0x0F73, 8)):
        for o in (2, 4, 6):
            if (code, o) != (0x0F73, 4): n = R.choice([1, group * 8 - 1, group * 8, R.randrange(1, group * 8), 200]); case(f"q-lanes-{code:x}-{o}", vex(1, code, 0, o, x, y, b(n)))
    for pp, all_of in LANES.items():
        for code, kind in all_of.items():
            case(f"q-lanes{pp}-{code:x}", vex(pp, code & 0xFFFF, code >> 16, x, y, z), kind=kind)
    for pp, code, kind, tail in ONE: case(f"q-lanes{pp}-{code:x}-{tail.hex()}", vex(pp, code, 0, x, 0, y, tail), kind=kind[0] if len(kind) == 1 else {"Ds": "E", "Sd": "T"}[kind])
# What the optimizing generator adds, on 128 bits: `old` is a form with no VEX prefix, and `new` one with it, always the longer.
def body(r, m, tail=b""):
    if not isreg(m) and m[0] is None: return b((r & 7) << 3 | 4, m[2] << 6 | (m[1] & 7) << 3 | 5) + i32(m[3]) + tail
    return modrm(r, m) + tail
def ends(m): return (m, 0) if isreg(m) else (m[0] or 0, m[1] if m[1] is not None else 4)
def old(pp, code, w, r, m, tail=b"", low=False):
    base, index = ends(m); v = (w == 8) << 3 | (r >> 3) << 2 | (index >> 3) << 1 | base >> 3
    return (b([0, 0x66, 0xF3, 0xF2][pp]) if pp else b"") + (b(0x40 | v) if v or low else b"") + {0: b"", 0x0F: b(0x0F), 0x38: b(0x0F, 0x38), 0x3A: b(0x0F, 0x3A)}[code >> 8] + b(code) + body(r, m, tail)
def new(pp, code, w, r, l, m, tail=b""):
    base, index = ends(m); where = {0x0F: 1, 0x38: 2, 0x3A: 3}[code >> 8]
    return b(0xC4, (r >> 3 ^ 1) << 7 | (index >> 3 ^ 1) << 6 | (base >> 3 ^ 1) << 5 | where, (w == 8) << 7 | (15 - l) << 3 | pp, code) + body(r, m, tail)
def sized(w, code, r, m, tail=b""): return old(w == 2, code - (w == 1), w, r, m, tail, w == 1)
def spot(w=8):
    if R.random() < .15: return b"", (None, R.choice([rbx, rbp]), 0, w * R.randrange(-20, 20))
    return place(w)
def any_of(w, r): return (b"", r) if R.random() < .5 else spot(w)
def some(w, n): return b(n) if w == 1 else struct.pack("<h", n) if w == 2 else i32(n)
tables = []
NO_CARRY = [4, 5, 0, 1, 8, 9, 12, 13, 14, 15]
SINGLES = {0x58: "add", 0x59: "mul", 0x5C: "sub", 0x5E: "div", 0x51: "sqrt"}
for k in range(count):
    d, s, e = pick(), pick(), pick()
    for w in (1, 2, 4, 8):
        q = f"o{w}-"; top = 1 << (8 * w - 1)
        def small():
            n = R.choice([0, 1, -1, 5, 127, -128, top - 1, -top, R.randrange(-top, top)]); n = max(-top, min(top - 1, n)); return max(-2**31, min(2**31 - 1, n))
        for o, n in enumerate(["add", "or", "adc", "sbb", "and", "sub", "xor", "cmp"]):
            if o in (2, 3) and w < 4: continue
            before = R.choice([alu(0, pick(), pick()), op(4, 0x2B, pick(), pick()), old(0, 0x0FA3, 8, pick(), pick())]) if o in (2, 3) else b""
            look = (lambda *no: see2(SIGNED, *no) if R.random() < .7 else b"")
            set_up, m = any_of(w, s); case(q + n, before, set_up, sized(w, 8 * o + 3, d, m), look(d))
            set_up, m = spot(w); case(q + n + "-to", before, set_up, sized(w, 8 * o + 1, s, m), look()); case(q + n + "-to-reg", before, sized(w, 8 * o + 1, s, d), look(d))
            set_up, m = any_of(w, d); case(q + n + "-number", before, set_up, sized(w, 0x81, o, m, some(w, small())), look(d))
            if w > 1: case(q + n + "-byte", before, set_up, sized(w, 0x83, o, m, b(R.choice([0, 1, 2, -1, 127, -128]))), look(d))
        set_up, m = any_of(w, d); case(q + "test", set_up, sized(w, 0x85, s, m), look()); case(q + "test-number", set_up, sized(w, 0xF7, 0, m, some(w, small())), look())
        for o, n, code in ((2, "not", 0xF7), (3, "neg", 0xF7), (0, "inc", 0xFF), (1, "dec", 0xFF)):
            set_up, m = any_of(w, d); first = R.choice([b"", b"", movs(d, R.choice([0, 1, -1, 127, 128, 255, 256, 32767, 32768, 65535, 2**31 - 1, -2**31]))]); see3 = R.random() < .7
            case(q + n, first if m != d or not set_up else b"", set_up, sized(w, code, o, m), see2(SIGNED if n == "neg" else NO_CARRY, d) if see3 and n != "not" else b"")
        case(q + "not-flags", op(8, 0x3B, d, s), sized(w, 0xF7, 2, d), see2(SIGNED, d))
        set_up, m = spot(w); case(q + "store-number", set_up, sized(w, 0xC7, 0, m, some(w, small())))
        if w < 4:
            for name, code, wide_ in (("movsx", 0x0FBD + w, 4), ("movsx", 0x0FBD + w, 8), ("movzx", 0x0FB5 + w, 4)):
                set_up, m = any_of(w, s); case(f"{q}{name}{wide_}", set_up, old(0, code, wide_, d, m, low=w == 1))
            continue
        case(q + "lea-none", old(0, 0x8D, w, d, (None, s, R.randrange(4), number())))
        for o in (0, 4, 5, 7): set_up, m = spot(w); n = R.choice([1, 8 * w - 1, R.randrange(1, 8 * w)]); case(q + f"shift{o}-to", set_up, old(0, 0xC1, w, o, m, b(n)), see2([4, 5, 8, 9]) if o and R.random() < .6 else b""); case(q + f"shift-cl{o}-to", old(0, 0xD3, w, o, (rbx, None, 0, w * R.randrange(-9, 9))))
        case(q + "cdq", b(0x48, 0x99) if w == 8 else b(0x99)); c = R.choice(SIGNED); set_up, m = any_of(w, s); case(q + f"cmov{c}", set_up, sized(R.choice([1, 2, 4, 8]), 0x3B, pick(), pick()), old(0, 0x0F40 + c, w, d, m))
        for n, digit in (("blsi", 3), ("blsr", 1)): set_up, m = any_of(w, s); case(q + n, set_up, new(0, 0x38F3, w, digit, d, m), see2([4, 5, 8, 9], d) if R.random() < .7 else b"")
        set_up, m = any_of(w, s); case(q + "andn", set_up, new(0, 0x38F2, w, d, e, m), see2(SIGNED, d) if R.random() < .7 else b"")
        few = R.choice([b"", movi(s, big()), movs(s, R.choice([0, 0x0F0F0F0F, 0x7F7F7F7F, -2**31, -1]))])
        for n, pp in (("pdep", 3), ("pext", 2)):
            set_up, m = any_of(w, s); case(q + n, few, set_up, new(pp, 0x38F5, w, d, e, m)); case(q + n + "-flags", few, op(8, 0x3B, d, e), new(pp, 0x38F5, w, d, e, s), see2(SIGNED, d))
        low = pick(d); set_up, m = any_of(w, s); case(q + "mulx", set_up, new(3, 0x38F6, w, d, low, m)); case(q + "mulx-flags", op(8, 0x3B, d, e), new(3, 0x38F6, w, d, low, m if isreg(m) else s), see2(SIGNED, d, low))
        set_up, m = any_of(w, s); case(q + "rorx", set_up, new(3, 0x3AF0, w, d, 0, m, b(R.randrange(8 * w))))
        for o, n in ((0xA3, "bt"), (0xAB, "bts"), (0xBB, "btc")): case(q + n, old(0, 0x0F00 + o, w, s, d), see2([2, 3], d) if R.random() < .7 else b""); case(q + n + "-carry", old(0, 0x0F00 + o, w, s, d), op(8, R.choice([0x1B, 0x13]), e, pick()), see2(SIGNED, e))
        case(q + "jump-carry", old(0, 0x0FA3, w, s, d), short(R.choice([2, 3]), 10), movi(e, big()))
    for c in SIGNED: set_up, m = spot(1); case(f"o-set{c}-to", set_up, sized(R.choice([1, 2, 4, 8]), 0x3B, pick(), pick()), old(0, 0x0F90 + c, 4, 0, m, low=True))
    case("o-prefetch", b(0x0F, 0x18, 0x0B))
    # A table of offsets, as many as the code after the check allows, with constants after it.
    n = R.randrange(4); t = pick(); u = pick(t); ways = [movs(e if e not in (t, u) else pick(t, u), 7 + j) for j in range(4)]
    head = movs(u, n); size = 7 + 7 + 4 + 3 + (2 if t < 8 else 3)
    code = head + b"?" * size
    starts = []; rest = b""
    for j in range(4): starts.append(len(code) + len(rest)); rest += ways[j] + b(0xE9) + i32((3 - j) * 12)
    pooled = R.random() < .5
    ending = movs(t, 0) + movs(u, 0)
    # `lea r, [rip+pool-16]; mov r, [r+16+8]`
    load_pool = 7 + 4 + (1 if (t & 7) == 4 else 0) if pooled else 0
    table = len(code) + len(rest) + len(ending) + load_pool + 1
    lea_t = lambda r, to, at: rex(1, r, 0, 0) + b(0x8D, (r & 7) << 3 | 5) + i32(to - at - 7)
    dispatch = lea_t(t, table, len(head)) + old(0, 0x63, 8, u, (t, u, 2, 0)) 
    dispatch += alu(0, u, t) + op(4, 0xFF, 4, u)
    if len(dispatch) != size:
        # A base such as rbp or r13 needs one more byte, and a low register one less.
        grown = len(dispatch) - size; table += grown; starts = [it + grown for it in starts]
        dispatch = lea_t(t, table, len(head)) + dispatch[7:]
    entries = b"".join(i32(it - table) for it in starts); pool = table + len(entries); fill = -pool % 16 if pooled else 0
    tail_ = b""
    if pooled:
        at = len(head) + len(dispatch) + len(rest) + len(ending)
        tail_ = lea_t(t, pool + fill - 16, at) + op(8, 0x8B, t, (t, None, 0, 24))
        assert len(tail_) == load_pool, (len(tail_), load_pool, t)
    tables.append((f"0o-offsets{'-pool' if pooled else ''}", head + dispatch + rest + ending + tail_ + b(0xC3) + entries + b(*[0xCC] * fill) + (struct.pack("<3Q", *(R.getrandbits(64) for _ in range(3))) if pooled else b"")))
    x, y, z = (R.randrange(16) for _ in range(3))
    for f, (t, up, w) in enumerate((("s", "S", 4), ("d", "d", 8))):
        pp = 2 + f
        for code, n in SINGLES.items():
            case(f"o{t}-{n}", old(pp, 0x0F00 + code, 4, x, y), kind=up); set_up, m = any_of(w, z); case(f"o{t}-{n}-vex", set_up, new(pp, 0x0F00 + code, 4, x, y, m), kind=up)
        how = b(8 | R.randrange(4)); case(f"o{t}-round", old(1, 0x3A0A + f, 4, x, y, how), kind=up); set_up, m = any_of(w, z); case(f"o{t}-round-vex", set_up, new(1, 0x3A0A + f, 4, x, y, m, how), kind=up)
        case(f"o{t}-fma", new(1, 0x38B9, 8 * f, x, y, z), kind=up); set_up, m = any_of(w, y); case(f"o{t}-compare", set_up, new(f, 0x0F2E, 4, x, 0, m), see2([2, 3, 4, 5, 6, 7, 10, 11]), kind=t)
        set_up, m = spot(w); case(f"o{t}-load", set_up, new(pp, 0x0F10, 4, x, 0, m)); case(f"o{t}-store", set_up, new(pp, 0x0F11, 4, x, 0, m))
        for iw in (4, 8):
            set_up, m = any_of(iw, s); case(f"o{t}-from-int{iw}", old(pp, 0x0F2A, iw, x, s), kind=up); case(f"o{t}-from-int{iw}-vex", set_up, new(pp, 0x0F2A, iw, x, y, m), kind=up)
            set_up, m = any_of(w, y); case(f"o{t}-to-int{iw}", old(pp, 0x0F2C, iw, d, y), kind=t); case(f"o{t}-to-int{iw}-vex", set_up, new(pp, 0x0F2C, iw, d, 0, m), kind=t); case(f"o{t}-to-int{iw}-flags", op(8, 0x3B, d, s), old(pp, 0x0F2C, iw, d, y), see2(SIGNED, d), kind=t)
        set_up, m = any_of(w, z); case(f"o{t}-convert", old(pp, 0x0F5A, 4, x, y), kind="tE"[f]); case(f"o{t}-convert-vex", set_up, new(pp, 0x0F5A, 4, x, y, m), kind="tE"[f])
        case(f"o{t}-from-xmm", new(1, 0x0F7E, w, x, 0, d)); case(f"o{t}-to-xmm", new(1, 0x0F6E, w, x, 0, s))
    set_up, m = spot(16); case("o-load16", set_up, new(0, 0x0F10, 4, x, 0, m)); case("o-store16", set_up, new(0, 0x0F11, 4, x, 0, m)); case("o-move16", new(0, 0x0F28, 4, x, 0, y))
    case("o-shuffle", new(1, 0x0F70, 4, x, 0, y, b(R.randrange(256)))); case("o-align", old(1, 0x3A0F, 4, x, y, b(R.choice([0, 1, 8, 15, 16, 17, 31, 32]))))
    for pp, code in ((1, 0x0FD7), (0, 0x0F50), (1, 0x0F50)): case(f"o-signs-{pp}{code:x}", new(pp, code, 4, d, 0, y))
    for code, group in ((0x0F71, 2), (0x0F72, 4), (0x0F73, 8)):
        for o in (2, 4, 6):
            if (code, o) != (0x0F73, 4): case(f"o-shift-lanes-{code:x}-{o}", old(1, code, 4, o, x, b(R.choice([1, group * 8 - 1, group * 8, R.randrange(1, group * 8)]))))
    # The few instructions on 256 bits that are left. What counts of their results is the lower half, and here nothing in xmm15.
    long = lambda pp, code, r, l, m, tail=b"": (lambda it: it[:2] + b(it[2] | 4) + it[3:])(new(pp, code, 4, r, l, m, tail))
    for code, w in ((0x3878, 1), (0x3879, 2), (0x3858, 4), (0x3859, 8)): set_up, m = spot(w); case(f"o-wide-spread{w}", set_up, long(1, code, x, 0, m))
    set_up, m = spot(8); case("o-wide-load", set_up, long(0, 0x0F10, x, 0, m)); case("o-wide-move", long(0, 0x0F28, x, 0, y))
    for pp, code in ((1, 0x0FD7), (0, 0x0F50), (1, 0x0F50)): case(f"o-wide-signs-{pp}{code:x}", long(1, 0x3A38, x, y, z, b(1)), long(pp, code, d, 0, x))
    set_up, m = any_of(16, z); case("o-blend", set_up, new(1, 0x3A4C, 4, x, y, m, b(x << 4)))
    for pp, all_of in LANES.items():
        for code, kind in {**all_of, **({0x0FF5: "0", 0x3804: "0"} if pp else {})}.items():
            it, w = code & 0xFFFF, 8 if code >> 16 else 4
            if (it >> 8) != 0x38 or it not in (0x3845, 0x3846, 0x3847): case(f"o-lanes{pp}-{it:x}", old(pp, it, 4, x, y), kind=kind)
            set_up, m = any_of(16, z); case(f"o-lanes{pp}-{code:x}-vex", set_up, new(pp, it, w, x, y, m), kind=kind)
    for f, t in enumerate("SD"):
        for n in (0, 1, 2, 4): set_up, m = any_of(16, z); case(f"o-lanes-c2-{t}{n}", old(f, 0x0FC2, 4, x, y, b(n)), kind=t); case(f"o-lanes-c2-{t}{n}-vex", set_up, new(f, 0x0FC2, 4, x, y, m, b(n)), kind=t)
    for pp, code, kind, tail in ONE:
        kind = kind[0] if len(kind) == 1 else {"Ds": "E", "Sd": "T"}[kind]
        if (code >> 8) != 0x38 or code < 0x3850: case(f"o-one{pp}-{code:x}-{tail.hex()}", old(pp, code, 4, x, y, tail), kind=kind)
        if code not in (0x0F5A, 0x0FE6): set_up, m = spot(16); case(f"o-one{pp}-{code:x}-{tail.hex()}-from", set_up, new(pp, code, 4, x, 0, m, tail), kind=kind)
cases += tables
# Two ways to the instruction that reads the flags, which each way sets in its own manner. Only what they have in common can be read.
RESULT, SIGN, EQUAL = [0, 1, 4, 5, 8, 9, 12, 13, 14, 15], [4, 5, 8, 9], [4, 5]
def setter(kind):
    d, s, w = pick(), pick(), R.choice([4, 8])
    if kind == "sub": return R.choice([op(w, 0x3B, d, s), op(w, 0x2B, d, s), op(w, 0x83, 7, d) + b(R.randrange(128))]), RESULT
    if kind == "add": return op(w, 0x03, d, s), RESULT
    if kind == "logic": return R.choice([op(w, 0x85, d, s), op(w, 0x23, d, s), op(w, 0x33, d, d), op(w, 0x0B, d, s)]), RESULT
    if kind == "step": return op(w, 0xFF, R.randrange(2), d), RESULT
    if kind == "shift": return op(w, 0xC1, R.choice([4, 5, 7]), d) + b(R.randrange(1, 31)), SIGN
    return b(0xF0) + op(w, 0x1B1, d, (rbx, None, 0, 8 * R.randrange(-100, 100))), EQUAL
for k in range(count):
    kinds = ["sub", "add", "logic", "step", "shift", "cas"]
    for x in range(6):
        for y in range(6):
            if x == y: continue
            (one, a), (two, c) = setter(kinds[x]), setter(kinds[y]); both = [it for it in a if it in c]
            way = op(8, 0x3B, pick(), pick()) + short(R.choice(CONDITIONS), len(one) + 5) + one + jmp(len(two)) + two
            case(f"join-{kinds[x]}-{kinds[y]}", way, movs(pick(), number()), cmov(R.choice(both), pick(), pick()), see2(both))
with open(out, "wb") as f:
    f.write(struct.pack("<I", len(cases)))
    for name, code in cases: f.write(struct.pack("<I", len(code)) + code + struct.pack("<I", len(name)) + name.encode())
print(len(cases), "cases")
