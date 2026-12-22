# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""linked.py X86 ARM64 PLACES [PROCESSES] [CACHE]: proves that the code in a linked ARM64 program does what the code in the same program for x86-64
Linux does. If a theorem covers the x86-64 file, as it does for `verdict`'s, this carries it over to the code that is really in the ARM64 file, after its linker.

Both files are only read. The code of each function of the program is cut at its instructions, where the translator says that the ARM64 code
of each begins (PLACES is places.rt, compiled). That is a hint, and nothing rests on it: from each cut both processors run, by
Valgrind's models, from any registers and memory that are alike, and Z3 or Bitwuzla proves that they reach the same next cut, or leave to
the same item or the same address, alike again, and that the ARM64 code has read and written only where the other one did. So by induction the whole run is alike, over all branches and loops, and between instructions too.

- Alike means that the 16 registers and all memory are equal, and so are as many low bits of each vector register as both sides are proved
  to keep (each cut has its number of bits, found by lowering it until all proofs hold). x86-64's flags and ARM64's other registers may be anything at a cut.
- Addresses are the exception: the files have their items at different places. The address of an item, or of a place in it, stands for the
  same item in both. So the proof is for programs that do not count on the numbers of addresses of code, constants and variables, or on where
  in one another they are. The linkers keep each item's alignment.
- Constants and variables are compared byte for byte, and the addresses in them item for item.
- Where the optimizing generator saves a vector of 16 bytes with an instruction for 32, nothing else reads the other 16 bytes in the frame (see `is_half`).
- Where a function saves a register with one double in it whole, the 8 bytes above the double are not alike in its frame. Nothing but the loads of the same place names them in the function (see
  `may_be_unlike`), and what they load counts as unlike. That nothing reads them by a pointer is assumed.
- Up to which NaN an operation on floats gives, and with one thread. threads.py is about several, and about the barriers.

The runtime, which is another for x86-64 Linux, is named and not proved, unless the first file is the `.whole` that `rattle compile --x86-64-output` also writes: the
same program with ARM64's runtime before its translation. Then only what is ARM64 code from the start is left: the routine for system calls, and a thread's end."""
import bisect, collections, hashlib, itertools, multiprocessing, os, pickle, re, struct, subprocess, sys, tempfile, time
import capstone, z3
from elftools.elf.elffile import ELFFile
import prove
from prove import A, AO, AV, NAMES, TO, V, X, XO, XV, Unknown, simplify
MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); MD.detail = True; x86 = capstone.x86
BASE = prove.BASE; UPPER_15 = 1 << 23     # the upper half of ymm15, which ARM64 has in v17, is alike where it has a use
class File:
    def __init__(s, path):
        s.elf = ELFFile(open(path, "rb")); s.segments = [(p["p_vaddr"], p["p_memsz"], p.data()) for p in s.elf.iter_segments("PT_LOAD")]
        s.sections = {x.name: (x["sh_addr"], x["sh_addr"] + x["sh_size"]) for x in s.elf.iter_sections()}; seen = collections.Counter(); s.functions, s.variables = {}, {}
        for x in s.elf.get_section_by_name(".symtab").iter_symbols():
            kind = x["st_info"]["type"]
            if kind == "STT_FUNC": s.functions[x.name, seen[x.name]] = (x["st_value"], x["st_size"]); seen[x.name] += 1
            if kind == "STT_OBJECT": s.variables[x.name, seen[x.name]] = (x["st_value"], x["st_size"]); seen[x.name] += 1
        s.moved = {at: to for at, _, to in struct.iter_unpack("<QQQ", s.bytes(*s.sections.get(".rela.dyn", (0, 0))))}
        s.after = {}
        s.order = sorted((at, size, name) for name, (at, size) in s.functions.items()); s.starts = [f[0] for f in s.order]
    def between(s):
        """What lies after a function and has no name: tables of numbers and distances. By the function's name, where they are."""
        ends = s.sections[".text"][1]; out = {}
        for (at, size, name), then in zip(s.order, s.starts[1:] + [ends]):
            start = -(-(at + size) // 16) * 16; d = s.bytes(start, then).rstrip(b"\xcc") if start < then else b""
            if d: out[name] = (start, d)
        return out
    def bytes(s, a, b):
        for at, size, d in s.segments:
            if at <= a < at + size: d = d[a - at:b - at]; return d + bytes(b - a - len(d))
        return b""
    def owner(s, a): k = bisect.bisect_right(s.starts, a) - 1; return s.order[k] if k >= 0 and a < s.order[k][0] + max(s.order[k][1], 1) else None
class Apple(File):
    """A program for macOS or iOS. Its file doesn't have the sizes of its functions, so they come from the same program for ARM64 Linux; nothing rests on them, as code left out of a function would
    be missing in its proof. Its first section holds the list of addresses, and then the constants."""
    def __init__(s, path, linux):
        d = open(path, "rb").read(); at = 32; s.segments, parts, order = [], {}, []; seen = collections.Counter(); s.functions, s.variables = {}, {}; hint = File(linux)
        for _ in range(struct.unpack_from("<I", d, 16)[0]):
            c, size = struct.unpack_from("<II", d, at)
            if c == 0x19:
                a, n, o, m = struct.unpack_from("<4Q", d, at + 24)
                if m: s.segments.append((a, n, d[o:o + m]))
                for k in range(struct.unpack_from("<I", d, at + 64)[0]): q = at + 72 + 80 * k; a, n = struct.unpack_from("<QQ", d, q + 32); order.append(d[q:q + 16].rstrip(b"\0").decode()); parts[order[-1]] = (a, a + n)
            if c == 2: symbols, count, names, _ = struct.unpack_from("<4I", d, at + 8)
            at += size
        base = min(a for a, _, _ in s.segments); s.segments = [(a - base, n, x) for a, n, x in s.segments]; parts = {k: (a - base, b - base) for k, (a, b) in parts.items()}
        for k in range(count):
            x, kind, part, _, a = struct.unpack_from("<IBBHQ", d, symbols + 16 * k)
            if kind & 14 != 14: continue
            name = d[names + x:d.index(b"\0", names + x)].decode(); a -= base; key = name, seen[name]; seen[name] += 1
            if order[part - 1] == "__text": s.functions[key] = (a, hint.functions.get(key, (0, 0))[1])
            else: s.variables[key] = (a, hint.variables.get(key, (0, 0))[1])
        rows = [x for x in struct.iter_unpack("<QQQ", s.bytes(*parts["__const"])[:(parts["__const"][1] - parts["__const"][0]) // 24 * 24])]; n = next((k for k, x in enumerate(rows) if x[1] != 8), len(rows))
        s.moved = {a: to for a, _, to in rows[:n]}; start = parts["__const"][0]; begin = start + max(1, -(-24 * n // 4096)) * 4096; ours = hint.sections
        s.sections = {".rela.dyn": (start, start + 24 * n), ".rodata": (begin, parts["__text"][0]), ".text": parts["__text"], ".data": parts["__data"], ".bss": parts["__bss"]}
        for k in (".bss.tables", ".bss.thread"):
            if k in ours: s.sections[k] = tuple(parts["__bss"][0] + a - ours[".bss"][0] for a in ours[k])
        s.order = sorted((a, n, name) for name, (a, n) in s.functions.items()); s.starts = [f[0] for f in s.order]
def is_runtime(name): return name.startswith("_") and "::" not in name
# What the ARM64 file has in place of x86-64 code, and `mov x28, sp`, which it has before its start.
ANOTHER = ("_system_call", "_end_thread", "_ignore_action", "_arm64_padding"); FIRST = 0x910003fc
class Function:
    """One of the program's, in both files."""
    def __init__(s, name, x, a, code, arm):
        s.name, s.x, s.a, s.code, s.arm = name, x, a, code, arm; s.unlike = frozenset(); s.kind = 2 if is_runtime(name[0]) else 1; s.insts, s.tables, s.pool, s.why = {}, {}, None, None; at = 0; ends = set()
        s.inner = set()     # where jump tables start, of either kind
        waits = None
        while at < len(code) and at not in s.tables and at != s.pool:
            i = next(MD.disasm(code[at:at + 16], at, 1), None)
            if i is None: s.why = f"no instruction at {at}: {code[at:at + 8].hex()}"; return
            s.insts[at] = i; after = at + i.size
            if waits is not None:
                to, r = waits; o = i.operands; waits = None
                if i.id == x86.X86_INS_ADD and len(o) == 2 and o[1].type == x86.X86_OP_REG and o[1].reg == r or i.id == x86.X86_INS_IMUL: s.inner.add(to)
                elif i.id == x86.X86_INS_MOVSXD and o[1].type == x86.X86_OP_MEM and o[1].mem.base == r and o[1].mem.scale == 4: s.inner.add(to); s.tables[to] = None
                else: s.pool = to + 16
            if (to := s.address(i)) is not None and 0 < to < len(code): waits = (to, i.operands[0].reg)
            at = after
        s.end = at
    def address(s, i):
        """What an instruction takes the address of."""
        if i.id == x86.X86_INS_LEA and i.operands[1].mem.base == x86.X86_REG_RIP: return i.address + i.size + i.operands[1].mem.disp
    def target(s, i):
        if i.id != x86.X86_INS_INVALID and (capstone.CS_GRP_JUMP in i.groups or capstone.CS_GRP_CALL in i.groups) and i.operands[0].type == x86.X86_OP_IMM: return i.operands[0].imm
    def own(s): return [at for at, i in sorted(s.insts.items()) if s.target(i) in (0, s.end) and i.id != x86.X86_INS_CALL]
    def references(s, again):
        for at, i in sorted(s.insts.items()):
            to, by = s.address(i), s.target(i)
            if to is not None and not 0 < to < len(s.code): yield at << 1 | 1
            if by is not None and (not 0 <= by <= s.end or i.id == x86.X86_INS_CALL and by in (0, s.end) or at in again): yield at + i.size - 4 << 1
    def cut(s, places):
        """Decides where to cut, from where the translator says that each instruction's code is."""
        s.places = places; order = sorted(s.insts); s.goes = {}; cuts = set(order); rows = []; s.after = dict(zip(order, order[1:] + [s.end]))
        for at in order:
            i = s.insts[at]; to = s.target(i); on = s.after[at]; ends = i.id in (x86.X86_INS_JMP, x86.X86_INS_RET, x86.X86_INS_UD2, x86.X86_INS_INT3)
            s.goes[at] = ([] if ends else [on]) + ([to] if to is not None and i.id != x86.X86_INS_CALL and 0 <= to < s.end else [])
            if i.id == x86.X86_INS_CALL: s.goes[at] = []
            if i.id in (x86.X86_INS_CQO, x86.X86_INS_CDQ) and on in s.insts and s.insts[on].id == x86.X86_INS_IDIV: cuts.discard(on)     # ARM64 divides the lower half
            if (a := s.address(i)) is not None and a in s.inner:     # from there to the jump is one piece
                k = on
                while k in s.insts:
                    cuts.discard(k)
                    if s.insts[k].id == x86.X86_INS_JMP and s.target(s.insts[k]) is None: break
                    k = s.after[k]
                entries = s.entries(a); s.goes[k] = entries; s.tables[a] = entries
                rows.append(at)
        # Jumps in a row are 5 bytes each. The number of the jump, which is made no larger than there are, and 5 times that are part of the piece.
        reached = {t for at in order for t in s.goes[at] if t != s.after[at] or s.insts[at].id in (x86.X86_INS_JMP, x86.X86_INS_CALL)}
        for at in rows:
            p = (back := dict(zip(order[1:], order))).get(at); had = []
            if p is None or s.insts[p].id != x86.X86_INS_LEA or s.insts[p].operands[1].mem.scale != 4 or s.insts[p].operands[1].mem.base != s.insts[p].operands[1].mem.index: continue
            while p is not None and len(had) < 6 and s.after[p] not in reached and s.after.get(p) == (had[-1] if had else at) and s.insts[p].id != x86.X86_INS_CALL:
                had.append(p)
                if s.insts[p].id == x86.X86_INS_MOV and s.insts[p].operands[1].type == x86.X86_OP_IMM: cuts -= {at, *had[:-1]}; break
                p = back.get(p)
        # Flags, and the upper halves of the registers of 32 bytes, are not alike at a cut, so there is none where they have a use.
        live = dict.fromkeys(order, 0); changed = True; uses = {}
        for at in order:
            i = s.insts[at]; f = i.eflags; read = made = 0
            for k, n in enumerate("OF SF ZF AF PF CF".split()):
                if f & getattr(x86, f"X86_EFLAGS_TEST_{n}", 0): read |= 1 << k
                if f & sum(getattr(x86, f"X86_EFLAGS_{w}_{n}", 0) for w in ("MODIFY", "SET", "RESET", "UNDEFINED")): made |= 1 << k
            if i.id == x86.X86_INS_CALL or "comis" in i.mnemonic: made = 63     # which Capstone doesn't say of the latter
            for n, o in enumerate(i.operands):
                if o.type == x86.X86_OP_REG and x86.X86_REG_YMM0 <= o.reg <= x86.X86_REG_YMM15:
                    b = 1 << 8 + o.reg - x86.X86_REG_YMM0
                    if is_half(i) and n: continue
                    if o.access & capstone.CS_AC_READ or n: read |= b
                    if o.access & capstone.CS_AC_WRITE and not n: made |= b
            if i.mnemonic in ("vzeroupper", "vzeroall"): made |= 0xffff00
            if i.mnemonic == "vinserti128" or i.mnemonic == "vinsertf128": read &= ~(1 << 8 + i.operands[1].reg - x86.X86_REG_YMM0)     # of that it takes the lower half
            uses[at] = read, made
        while changed:
            changed = False
            for at in reversed(order):
                read, made = uses[at]; v = read
                for g in s.goes[at]: v |= live.get(g, 0) & ~made
                if v != live[at]: live[at] = v; changed = True
        s.live = live; s.cuts = {0} | {at for at in cuts if not live[at] & ~UPPER_15}
        s.back = {}
        for at in order:
            before = next((p for p in (at - n for n in (2, 3, 4, 5, 6, 7, 8)) if p in s.insts and s.after[p] == at), None)
            if places[at] not in s.back or before is not None and s.insts[before].id == x86.X86_INS_CALL: s.back[places[at]] = at
        s.stops = {places[c] for c in s.cuts}
    def entries(s, a):
        if a not in s.tables:     # jumps in a row
            out = []
            while a in s.insts and s.insts[a].id == x86.X86_INS_JMP and s.target(s.insts[a]) is not None: out.append(a); a = s.after[a]
            return out
        ends = [t for t in s.tables if t > a] + [s.pool or len(s.code)]; out = []
        for k in range(a, min(ends) - 3, 4):
            to = a + struct.unpack_from("<i", s.code, k)[0]
            if to not in s.insts: break
            out.append(to)
        return out
IS_WHOLE = False
def items(program, arm):
    """Where each item of the first file is in the second one."""
    wrong = []; delta = {n: arm.sections[n][0] - program.sections[n][0] for n in (".rodata", ".data", ".bss", ".bss.tables", ".bss.thread", ".rela.dyn") if n in program.sections and n in arm.sections}
    ours, theirs = program.between(), arm.between(); tables = sorted((start, len(d), theirs[n][0]) for n, (start, d) in ours.items() if n in theirs)
    def there(to):
        f = program.owner(to)
        for start, size, other in tables:
            if start <= to < start + size: return other + to - start
        if f: return arm.functions[f[2]][0] if to == f[0] and f[2] in arm.functions else None
        if to == 0: return 0     # where the file is
        for n, d in delta.items():
            if program.sections[n][0] <= to <= program.sections[n][1]: return to + d
    for n, (start, d) in ours.items():
        if n not in theirs or len(theirs[n][1]) != len(d):
            if not n[0].startswith("_"): wrong.append(f"the table after {n[0]}")
            continue
        other, e = theirs[n]
        k = 0
        while k < len(d):
            if d[k] == e[k]: k += 1; continue
            # This byte is part of a distance, which leads to the same item in both.
            leads = lambda j: (to := there(start + j + struct.unpack_from("<i", d, j)[0])) is not None and to == other + j + struct.unpack_from("<i", e, j)[0]
            found = next((j for j in range(max(k - 3, 0), min(k, len(d) - 4) + 1) if leads(j)), None)
            if found is None: wrong.append(f"the table after {n[0]}, at {k}"); break
            k = found + 4
    for n in (".rodata", ".data"):
        if n not in program.sections: continue
        a, b = program.sections[n]; p, q = bytearray(program.bytes(a, b)), bytearray(arm.bytes(a + delta[n], b + delta[n]))
        for k in range(-a % 8, len(p) - 7, 8):
            to = program.moved.get(a + k)
            if (a + k + delta[n] in arm.moved) != (to is not None) or to is not None and there(to) != arm.moved[a + k + delta[n]]:
                f = program.owner(to) if to else None; wrong.append(f"the address at {a + k:#x} of {n}, to {f[2][0] if f else to}"); 
            if to is not None: p[k:k + 8] = q[k:k + 8] = bytes(8)
        if p != q: wrong.append(f"{n} differs")
    for name, (at, size) in program.variables.items():
        if is_runtime(name[0]) and not IS_WHOLE: continue
        if arm.variables.get(name) != (there(at), size): wrong.append(f"the variable {name[0]}")
    return there, wrong
# ---------------------------------------------------------------- one piece
def is_half(i):
    """Whether it saves or loads a vector of 16 bytes with an instruction for 32. The compiler makes code for ARM64 with vectors of 16 bytes only, but for ymm15 in its routines on bytes and where two are
    joined to test them; the optimizing generator still saves a register whole. ARM64's code leaves the upper 16 bytes alone, and the same is assumed here of x86-64's: that no other instruction reads
    those bytes in the frame. What such an instruction loads there may be anything, so if the program used it, the proof would fail."""
    return i.mnemonic.startswith("vmov") and len(i.operands) == 2 and any(o.type == x86.X86_OP_MEM for o in i.operands) and any(o.type == x86.X86_OP_REG and x86.X86_REG_YMM0 <= o.reg < x86.X86_REG_YMM15 for o in i.operands)
def saved(i):
    """The place in its own frame, by register and distance, where an instruction for 16 bytes saves a vector register whole or loads it from, and which register."""
    o = i.operands
    if i.mnemonic not in ("movups", "vmovups", "movaps", "vmovaps") or len(o) != 2 or not any(p.type == x86.X86_OP_MEM for p in o): return None
    m, v = (o[0], o[1]) if o[0].type == x86.X86_OP_MEM else (o[1], o[0])
    if v.type != x86.X86_OP_REG or not x86.X86_REG_XMM0 <= v.reg <= x86.X86_REG_XMM15 or m.mem.index or i.reg_name(m.mem.base) not in ("rsp", "rbp"): return None
    return (i.reg_name(m.mem.base), m.mem.disp), v.reg - x86.X86_REG_XMM0, m is o[0]
def may_be_unlike(f, place):
    """A register that holds one double may be saved whole, and what is above the double is then not alike in the frame either: x86-64 keeps what was there, ARM64 clears it. That does no harm
    where the 8 bytes are only loaded back into a register, whose upper half then counts as unlike. This looks for any other instruction of the function that names them, or their address."""
    base, at = place
    for i in f.insts.values():
        for n, o in enumerate(i.operands):
            if base == "rbp" and n == 0 and o.type == x86.X86_OP_REG and i.reg_name(o.reg) == "rbp" and i.id not in (x86.X86_INS_PUSH, x86.X86_INS_POP, x86.X86_INS_CMP, x86.X86_INS_TEST):
                if not (i.id == x86.X86_INS_MOV and i.op_str == "rbp, rsp" or i.id == x86.X86_INS_LEA and i.reg_name(i.operands[1].mem.base) == "rsp" and not i.operands[1].mem.index): return False     # not a frame's
            if o.type != x86.X86_OP_MEM or not o.mem.base or i.reg_name(o.mem.base) != base: continue
            if (w := saved(i)) is not None and w[0] == place: continue
            size = 16 if i.id == x86.X86_INS_LEA else o.size
            if o.mem.disp < at + 16 and at + (0 if i.id == x86.X86_INS_LEA else 8) < o.mem.disp + size: return False
    return True
class Piece:
    """What both processors do from one cut to the next. Items get their names in the order in which they appear."""
    def __init__(s, f, start, there, arm_file):
        s.f, s.start, s.there, s.names, s.exits = f, start, there, {}, {}; todo, s.inside = [start], []
        while todo:
            at = todo.pop()
            if at in s.inside or at not in f.insts: continue
            s.inside.append(at); todo += [g for g in f.goes[at] if g not in f.cuts]
        s.inside.sort(); s.ranges = [(f.places[at], f.places[f.after[at]] if f.after[at] in f.places_at else f.code_end) for at in s.inside]
        text = " ".join(f.insts[at].op_str for at in s.inside); s.touched = sorted({int(k) for k in re.findall(r"[xy]mm(\d+)", text)} | ({15} if any(f.insts[at].mnemonic.startswith("rep") for at in s.inside) else set()))
        s.has_table = next((a for at in s.inside if (a := f.address(f.insts[at])) is not None and a in f.inner), None); s.arm_table = None
    def name(s, address): return s.names.setdefault(address, len(s.names))
    def item(s, address): return z3.BitVec(f"item{s.name(address)}", 64)
    def of_x86(s, off, is_address=False):
        """Where an address in the first file is in the second, from this function's start."""
        f = s.f
        # The constants at the end are read from 16 bytes before them, where there may still be code.
        if is_address and f.pool is not None and f.pool - 16 <= off < len(f.code): return ("pool", off - f.pool)
        if off == f.end < len(f.code): return f.code_end
        if 0 <= off < len(f.code):
            if off in f.insts: return f.places[off]
            if off in f.tables: return ("table", off)
        if off == 0: return 0
        to = s.there(f.x + off)
        if to is None and off == f.end: return f.code_end     # a jump that never runs may lead to the end
        if to is None: raise Unknown(f"the address of {hex(f.x + off)}")
        return to - f.a
    def key(s, widths):
        """The bytes of both, with names for what is outside, and how far jumps go. Pieces with the same key have the same proof and the same ways out."""
        f = s.f; base = f.places[s.start]; out = [tuple((k, widths[k]) for k in s.touched), [bool(f.live[g] & UPPER_15) for at in s.inside for g in [at] + f.goes[at] if g in f.live]]
        for at in s.inside:
            i = f.insts[at]; code = bytes(i.bytes); to = f.address(i); by = f.target(i)
            if to is not None: out.append((at - s.start, code[:3], i.size, "T" if to in f.inner else s.name(s.of_x86(to, True))))
            elif by is not None: out.append((at - s.start, code[:2 if code[0] == 15 else 1], by - s.start if 0 <= by < f.end else None, s.name(s.of_x86(by))))
            else: out.append((at - s.start, code))
            if (w := saved(i)) is not None and w[0] in f.unlike: out.append("unlike")
            if to is not None and to in f.inner: out.append(tuple((t - s.start, s.name(f.places[t])) for t in f.tables[to] or f.entries(to)))
        for a, b in s.ranges:
            for k in range(a, b, 4):
                w = f.word(k); to = None; kind = w
                if w & 0x7c000000 == 0x14000000: to = k + ((w & 0x3ffffff ^ 0x2000000) - 0x2000000) * 4; kind = w & 0xfc000000
                elif w & 0xff000010 == 0x54000000 or w & 0x7e000000 == 0x34000000: to = k + ((w >> 5 & 0x7ffff ^ 0x40000) - 0x40000) * 4; kind = w & 0xff00001f
                elif w & 0x7e000000 == 0x36000000: to = k + ((w >> 5 & 0x3fff ^ 0x2000) - 0x2000) * 4; kind = w & 0xfff8001f
                elif (found := f.taken(k)) is not None: d, to, size = found; kind = ("address", d, size)
                if to is not None: to = ("in", to - base) if any(p <= to < q for p, q in s.ranges) else s.name(s.of_arm(to, isinstance(kind, tuple)))
                out.append((k - base, kind, to))
        return tuple(out)
    def of_arm(s, off, is_address=False):
        f = s.f
        if isinstance(off, int) and 0 <= off < len(f.arm):
            if is_address and f.arm_pool is not None and off >= f.arm_pool - 16: return ("pool", off - f.arm_pool)
            for x, a in f.arm_tables.items():
                if a == off: return ("table", x)
        return off
    # What takes the place of an instruction that has to do with addresses.
    def instead(s, pc, st):
        f = s.f; off = pc - BASE; st.last = off
        if prove.ARCH is X:
            i = f.insts.get(off); s.restore(st)
            if i is None: raise Unknown("a jump into an instruction")
            if i.id in (x86.X86_INS_BT, x86.X86_INS_BTS, x86.X86_INS_BTR, x86.X86_INS_BTC) and i.operands[0].type == x86.X86_OP_REG: st.before = st.m, st.touched
            if i.id in (x86.X86_INS_DIV, x86.X86_INS_IDIV): s.divides(st, i)
            if is_half(i): st.before = ("half", st.m, st.touched, next(o.reg for o in i.operands if o.type == x86.X86_OP_REG) - x86.X86_REG_YMM0, i.operands[0].type == x86.X86_OP_MEM)
            if (w := saved(i)) is not None and w[0] in f.unlike: st.before = ("unlike", *w[1:])
            to = f.address(i)
            if to is None: return None
            r = NAMES.index(i.reg_name(i.operands[0].reg)); st.put(XO[NAMES[r]], s.table_name() if to in f.inner else s.item(s.of_x86(to, True))); return pc + i.size
        if not any(p <= off < q for p, q in s.ranges): raise Unknown("ARM64 code of another piece")
        found = f.taken(off)
        if found is None: return None
        d, to, size = found; whose = s.of_arm(to, True)
        if size == 12 and f.word(off + 4) >> 24 == 0xb9: st.put(AO[15], z3.FreshConst(z3.BitVecSort(64), "left"))
        if s.has_table is not None and to == f.places[s.has_table]: v = s.table_name()
        elif isinstance(whose, int) and 0 <= whose < len(f.arm):
            if whose not in f.back: raise Unknown("the address of a place in the code")
            v = V(BASE + f.back[whose], 64)
        else: v = s.item(whose)
        st.put(AO[d], v); return pc + size
    def divides(s, st, i):
        """x86-64 stops the program where the divisor is 0 or a quotient doesn't fit, which the theorem about it rules out."""
        o = i.operands[0]; w = 8 * o.size
        if o.type != x86.X86_OP_REG: return
        n = REGISTERS[i.reg_name(o.reg)]; d = simplify(z3.Extract(w - 1, 0, st.get(XO[n], 64))); st.c = z3.And(st.c, d != 0)
        if i.id == x86.X86_INS_IDIV: st.c = z3.And(st.c, z3.Not(z3.And(d == V(-1, w), simplify(z3.Extract(w - 1, 0, st.get(XO["rax"], 64))) == V(1 << w - 1, w))))
    def restore(s, st):
        """Valgrind's model of an operation on a bit of a register writes the register to memory and back, which the processor doesn't."""
        if getattr(st, "before", None) is not None and isinstance(st.before[0], str) and st.before[0] == "unlike":
            _, k, is_store = st.before; st.before = None; at = st.touched[-1][0]
            if is_store: st.m = without(st.m, at); st.unlike = getattr(st, "unlike", ()) + (at,)
            else: st.put(XV[k] + 8, z3.FreshConst(z3.BitVecSort(64), "left_above"))
        if getattr(st, "before", None) is not None and isinstance(st.before[0], str):
            _, m, touched, k, is_store = st.before; st.before = None; at = st.touched[-1][0]; st.touched = touched + ((at, 16),)
            if is_store:
                for b in range(16): m = z3.Store(m, simplify(at + b), z3.Extract(8 * b + 7, 8 * b, st.get(XV[k], 128)))
                st.m = m
            else: st.put(XV[k] + 16, z3.FreshConst(z3.BitVecSort(128), "left_upper"))
        if getattr(st, "before", None) is not None: (st.m, st.touched), st.before = st.before, None
    def table_name(s): return z3.BitVec("table", 64)
    def table(s): return s.has_table if prove.ARCH is X else s.f.places[s.has_table]
    def from_table(s, at, size):
        """What is read from a jump table, which has to be within it."""
        if s.has_table is None or s.has_table not in s.f.literal: return None
        t = s.table_name()
        if not any(z3.eq(v, t) for v in variables(at)): return None
        rel = simplify(at - t); entries = s.f.tables[s.has_table]; code, start = (s.f.code, s.has_table) if prove.ARCH is X else (s.f.arm, s.table()); r = V(0, size)
        if size != 32: raise Unknown("a table read otherwise")
        for k in range(len(entries)): r = z3.If(rel == 4 * k, V(int.from_bytes(code[start + 4 * k:start + 4 * k + 4], "little"), 32), r)
        s.inside_table = z3.Or([rel == 4 * k for k in range(len(entries))]); return r
    def ways(s, st, to):
        """Each way that a jump by a table can go, and none other."""
        if s.has_table is None: return None
        t = s.table_name(); real = simplify(z3.substitute(to, (t, V(BASE + s.table(), 64)))); solver = z3.Solver(); solver.set("timeout", 20000); solver.add(st.c)
        # That x86-64's code reads within the table is what the theorem about it says. ARM64's has to follow (see `prove`).
        if s.has_table in s.f.literal: st.c = z3.And(st.c, s.inside_table); solver.add(s.inside_table)
        out = []
        while (r := solver.check()) == z3.sat:
            v = solver.model().eval(real, True); solver.add(real != v); o = st.copy(); o.c = z3.And(o.c, real == v); off = v.as_long() - BASE
            if off not in (s.f.insts if prove.ARCH is X else s.f.back): raise Unknown("a jump into an instruction")
            # The registers that hold where it goes have that address, and it is the same in both.
            for k, held in list(o.r.items()):
                for j in range(4):
                    if z3.eq(simplify(z3.Extract(64 * j + 63, 64 * j, held)), to): o.put(k + 8 * j, V(BASE + (off if prove.ARCH is X else s.f.back[off]), 64))
            out.append((v.as_long(), o))
            if len(out) > 2000: raise Unknown("a jump to anywhere")
        if r != z3.unsat: raise Unknown("the ways of a table"); 
        return out
    def begin(s, arch, widths):
        regs = collections.defaultdict(lambda: V(0, 256)); st = prove.State(regs, prove.M0, z3.BoolVal(True)); tag = arch.name
        for k, n in enumerate(NAMES): st.put(XO[n] if arch is X else AO[TO[k]], z3.BitVec(n, 64))
        for k in range(16):
            w = widths[k]; v = [z3.BitVec(f"xmm{k}_{j}", 32) for j in range(4)]; own = [z3.BitVec(f"left_{tag}_{k}_{j}", 32) for j in range(4)]
            st.put((XV if arch is X else AV)[k], prove.join([v[j] if 32 * j < w else own[j] for j in range(4)]))
            if arch is X: st.put(XV[k] + 16, z3.BitVec(f"left_upper_{k}", 128))
        if arch is X: st.put(X.registers["d"][0] if "d" in X.registers else X.registers["dflag"][0], V(1, 64))
        else:
            st.put(A.registers["xsp"][0], V(prove.STACK - 0x40000, 64))
            for k in range(31):
                if k not in TO: st.put(AO[k], z3.BitVec(f"left_x{k}", 64))
            for k in range(16, 32): st.put(AV[k], z3.BitVec(f"left_v{k}", 128))
        if s.f.live[s.start] & UPPER_15: st.put(*((XV[15] + 16, z3.BitVec("upper_15", 128)) if arch is X else (AV[17], z3.BitVec("upper_15", 128))))
        for r in ("cc_dep1", "cc_dep2", "cc_ndep"): st.put(arch.registers[r][0], z3.BitVec(f"left_{r}_{tag}", 64))
        st.put(arch.registers["cc_op"][0], V(0, 64)); st.last = None; return st
    def run(s, arch, widths):
        f = s.f; prove.IS_LINKED, prove.INSTEAD, prove.TABLE, prove.FROM_TABLE = True, s.instead, s.ways, s.from_table; prove.WAYS.clear(); prove.GIVEN.clear(); prove.ALIGNED.clear()
        code, stops, at = (f.code, f.cuts, s.start) if arch is X else (f.arm, f.stops, f.places[s.start])
        class Stops:
            def __contains__(_, pc): return not 0 <= pc - BASE < len(code) or pc - BASE in stops or pc - BASE == (f.end if arch is X else f.code_end)
        prove.STOP = Stops(); st = s.begin(arch, widths)
        if arch is A and all(a == b for a, b in s.ranges): st.pc = V(BASE + at, 64); done = [st]
        else: done = prove.run(arch, code, st, 600, at)
        for st in done:
            s.restore(st)
            if st.trap: st.to = "stop"
            elif not z3.is_bv_value(st.pc): st.to = None
            else: off = st.pc.as_long() - BASE; st.to = s.name(s.of_x86(off) if arch is X else s.of_arm(off))
        return done
    def prove(s, widths, seconds):
        """For each way out, how many low bits of the vector registers are alike there, if all the rest is."""
        xs, as_ = s.run(X, widths), s.run(A, widths); out = {}; notes = set(); address = z3.BitVec("any_address", 64)
        if not xs or not as_: raise Unknown("no way through")
        def never(*claims):
            whole = claims[-1]; claims = [simplify(c) for c in claims]
            if any(z3.is_false(c) for c in claims): return True
            names = prove.alike(z3.Not(whole.arg(0) == whole.arg(1))) if len(claims) > 1 and whole.decl().kind() == z3.Z3_OP_DISTINCT and whole.num_args() == 2 and z3.is_bv(whole.arg(0)) else []
            for names in filter(None, (len(claims) > 1 and parts_of_8(whole), names)):
                solver = z3.Solver(); solver.set("timeout", 5000); solver.add(z3.substitute(whole, *names))
                if prove.second(solver, 20) == "unsat" or solver.check() == z3.unsat: return True
            solver = z3.Solver(); solver.set("timeout", 5000); solver.add(*claims); r = solver.check()
            if r == z3.unknown: r = {"sat": z3.sat, "unsat": z3.unsat}.get(prove.second(solver, seconds), z3.unknown)
            if r == z3.unknown: raise Unknown("both solvers ran out of time")
            return r == z3.unsat
        if len(as_) > 1 or not z3.is_true(simplify(as_[0].c)):
            for x in xs:
                if not never(x.c, *prove.ALIGNED, z3.Not(z3.Or([a.c for a in as_]))): return None, "a way that ARM64's code doesn't have"
        for x in xs:
            for a in as_:
                both = (x.c, a.c); one = len(xs) == len(as_) == 1
                if x.to != a.to:
                    if not never(*both): return None, f"{x.to} and {a.to}: they leave to different places"
                    continue
                if not one and never(*both): continue
                if x.to == "stop": continue
                if x.to is None and not never(*both, x.pc != a.pc): return None, "the address of the next instruction"
                if not z3.eq(simplify(a.get(A.registers["xsp"][0], 64)), V(prove.STACK - 0x40000, 64)): return None, "sp"
                for k, n in enumerate(NAMES):
                    p, q = x.get(XO[n], 64), a.get(AO[TO[k]], 64)
                    if not never(*both, p != q): return None, n
                m = a.m
                for at in getattr(x, "unlike", ()): m = without(m, at)
                if not z3.eq(x.m, m) and not never(*both, z3.Select(x.m, address) != z3.Select(m, address)): return None, "memory"
                # ARM64's code may only read and write where x86-64's does, as another place may not be there, or be another thread's.
                places = {p.get_id(): p for at, n in x.touched for k in range(n) for p in [simplify(at + k)]}
                for at, n in a.touched:
                    for k in range(n):
                        p = simplify(at + k)
                        if p.get_id() not in places and not never(*both, z3.And([p != q for q in places.values()])): return None, "it reads or writes in another place"
                kept = {}
                for k in s.touched:
                    kept[k] = 0
                    for w in (128, 64, 32):
                        p, q = simplify(z3.Extract(w - 1, 0, x.get(XV[k], 128))), simplify(z3.Extract(w - 1, 0, a.get(AV[k], 128)))
                        if never(*both, p != q): kept[k] = w; break
                        if any(never(*both, z3.Not(prove.nan_equal(p, q, lane))) for lane in (64, 32) if lane <= w): kept[k] = w; notes.add("up to NaN"); break
                # Which cut it goes to, or how it leaves.
                off = x.pc.as_long() - BASE if z3.is_bv_value(x.pc) else None
                where = (x.to, off - s.start if off is not None and 0 <= off < s.f.end else None)
                if where[1] is not None and s.f.live[off] & UPPER_15 and not never(*both, x.get(XV[15] + 16, 128) != a.get(AV[17], 128)): return None, "the upper half of ymm15"
                old = out.get(where)
                out[where] = kept if old is None else {k: min(kept[k], old[k]) for k in kept}
        return out, " ".join(sorted(notes))
def without(m, at):
    """The memory, but for the 8 bytes above a double at an address."""
    for b in range(8, 16): m = z3.Store(m, simplify(at + b), V(0, 8))
    return m
def lends(i):
    """Whether it may put an address in the frame anywhere but in `rsp`."""
    names = [i.reg_name(o.reg) if o.type == x86.X86_OP_REG else None for o in i.operands]
    if i.id == x86.X86_INS_LEA: m = i.operands[1].mem; return names[0] != "rsp" and any(r and i.reg_name(r) == "rsp" for r in (m.base, m.index))
    return i.id in (x86.X86_INS_MOV, x86.X86_INS_ADD, x86.X86_INS_SUB, x86.X86_INS_PUSH, x86.X86_INS_XCHG, x86.X86_INS_OR, x86.X86_INS_AND) and "rsp" in names[1 if i.id not in (x86.X86_INS_PUSH, x86.X86_INS_XCHG) else 0:] and names[0] != "rsp" or i.id == x86.X86_INS_PUSH and names == ["rsp"]
def parts_of_8(claim):
    """The same as `alike`, for parts of 8 bits even where they are in larger ones: those that something larger is made of."""
    if claim.decl().kind() != z3.Z3_OP_DISTINCT or claim.num_args() != 2 or not z3.is_bv(claim.arg(0)): return []
    sides = []; is_byte = lambda t: z3.is_bv(t) and t.size() == 8 and t.num_args() and t.decl().kind() != z3.Z3_OP_EXTRACT
    for t in (claim.arg(0), claim.arg(1)):
        found, todo, seen = collections.defaultdict(list), [t], set()
        while todo:
            t = todo.pop()
            if t.get_id() in seen: continue
            seen.add(t.get_id())
            if is_byte(t):
                of, inner = set(), [t]; had = set()
                while inner:
                    u = inner.pop()
                    if u.get_id() in had: continue
                    had.add(u.get_id())
                    if u.decl().kind() == z3.Z3_OP_EXTRACT or u.num_args() == 0 and not z3.is_bv_value(u): of.add(u.sexpr())
                    else: inner += u.children()
                found[frozenset(of)].append(t)
            else: todo += t.children()
        sides.append(found)
    names = []
    for of, ts in sides[0].items():
        for t in ts[:4]:
            name = None
            for u in sides[1].get(of, [])[:4]:
                solver = z3.Solver(); solver.set("timeout", 3000); solver.add(t != u)
                if solver.check() == z3.unsat: name = name if name is not None else z3.FreshConst(t.sort(), "part"); names.append((u, name))
            if name is not None: names.append((t, name))
    return names
REGISTERS = {**{n: n for n in NAMES}, **{"e" + n[1:]: n for n in NAMES[:8]}, **{n[1:]: n for n in NAMES[:8]}, **{n[1] + "l": n for n in NAMES[:4]}, **{n[1:] + "l": n for n in NAMES[4:8]}, **{n + p: n for n in NAMES[8:] for p in "dwb"}}
NOP, YIELD, AFTER_LOAD, FULL = 0xd503201f, 0xd503203f, 0xd50339bf, 0xd5033bbf
def barriers(f, at, a, b):
    """What is missing of what threads.py takes for granted: the barriers of an access that may race, next to it. In the program only an atomic operation may. Its generators load one into
    `rax`, and store one from `rax` or by `mov [rdi], rsi`; one in the function's own frame counts once its address is taken. In the runtime all accesses may race but for those on the thread's stack."""
    i = f.insts[at]; words = [f.word(k) for k in range(a, b, 4)]
    for w in words:
        if w >> 24 == 0xd5 and w not in (NOP, YIELD, AFTER_LOAD, FULL) and w & 0xffdfffe0 != 0xd51b4200: return f"an instruction for the system: {w:08x}"
    o = i.operands; places = [k for k, p in enumerate(o) if p.type == x86.X86_OP_MEM]
    if not places or i.id in (x86.X86_INS_LEA, x86.X86_INS_CALL, x86.X86_INS_JMP) or i.mnemonic.startswith("prefetch") or i.mnemonic == "nop": return None
    m = o[places[0]].mem; base = i.reg_name(m.base) if m.base else ""; is_ours = base in ("rsp", "rbp"); vector = any(p.type == x86.X86_OP_REG and i.reg_name(p.reg)[1:3] == "mm" for p in o)
    is_kept = (is_ours if f.kind == 2 else base == "rsp" and not f.is_lent)
    if any(p in i.mnemonic for p in ("lock", "xchg")) or i.prefix[0] == 0xf0:
        load = next((k for k, w in enumerate(words) if w & 0x3fe08000 == 0x08408000), None); store = next((k for k, w in enumerate(words) if w & 0x3fe08000 == 0x08008000), None)     # ldaxr, stlxr
        if load is None or store is None or FULL not in words[:load] or FULL not in words[store:]: return "a barrier of a locked instruction"
        # A store that did not succeed is tried again from the load. What is between them only makes x9 to x17 anew, and what the store needs is not among what it leaves.
        if words[store + 1] != 0x35000000 | (load - store - 1 & 0x7ffff) << 5 | words[store] >> 16 & 31: return "the way back of a locked instruction"
        if any(w & 0xff000010 != 0x54000000 and w & 0x7f20001f != 0x6b00001f and not 9 <= w & 31 <= 17 for w in words[load + 1:store]): return "a locked instruction that can be tried again"
        return None
    if is_kept: return None
    name = lambda p: i.reg_name(p.reg) if p.type == x86.X86_OP_REG else None; A_ = ("rax", "eax", "ax", "al"); is_store = places[0] == 0 and i.id not in (x86.X86_INS_CMP, x86.X86_INS_TEST)
    loads, stores = [k for k, w in enumerate(words) if is_access(w) == "load"], [k for k, w in enumerate(words) if is_access(w) == "store"]
    if f.kind == 1 and (vector or not (name(o[0]) in A_ and i.mnemonic.startswith("mov") if not is_store else i.id == x86.X86_INS_MOV and (name(o[1]) in A_ or name(o[1]) in ("rsi", "esi", "si", "sil") and base == "rdi" and not m.index and not m.disp))): return None
    if f.kind == 1 and i.mnemonic in ("movss", "movsd"): return None
    if f.name[0].startswith("rattle_"): return None     # the routines on bytes, whose memory no one else has
    if not is_store or f.kind == 2 and i.id != x86.X86_INS_MOV and not vector:
        if not loads or words[loads[-1] + 1:loads[-1] + 2] != [AFTER_LOAD]: return "the barrier after a load"
    if is_store and (not stores or FULL not in words[:stores[0]] or any(is_access(w) for w in words[words.index(FULL):stores[0]])): return "the barrier before a store"
def is_access(w):
    """A load or a store of one register, by ARM64's encoding."""
    if w & 0x3b000000 in (0x38000000, 0x39000000) or w & 0x3b200000 == 0x38000000: return "store" if w >> 22 & 3 == 0 or w >> 26 & 1 and w >> 22 & 3 == 2 else "load"
def variables(e, seen=None):
    todo, seen = [e], set()
    while todo:
        t = todo.pop()
        if t.get_id() in seen: continue
        seen.add(t.get_id())
        if t.num_args() == 0 and t.decl().kind() == z3.Z3_OP_UNINTERPRETED: yield t
        todo += t.children()
def taken(f, k):
    """An address that ARM64 code takes: the register, the address, and how long that code is."""
    w = f.word(k)
    if w & 0x9f000000 == 0x10000000:
        d = w & 31; to = k + (((w >> 5 & 0x7ffff) << 2 | w >> 29 & 3) ^ 1 << 20) - (1 << 20)
        if f.word(k + 4) == 0xb980000f | d << 5 and f.word(k + 8) == 0x8b0f0000 | d << 5 | d: return d, to + struct.unpack_from("<i", f.arm, to)[0], 12
        return d, to, 4
    if w & 0x9f000000 == 0x90000000:
        d = w & 31; n = f.word(k + 4); pages = (((w >> 5 & 0x7ffff) << 2 | w >> 29 & 3) ^ 1 << 20) - (1 << 20)
        if n & 0xffc003ff != 0x91000000 | d << 5 | d: raise Unknown("half an address")
        return d, ((f.a + k >> 12) + pages << 12) + (n >> 10 & 0xfff) - f.a, 8
Function.taken = taken; Function.word = lambda f, k: int.from_bytes(f.arm[k:k + 4], "little")
def hints(functions, tool):
    """Where the translator puts what. Whatever it says, the proof is of the file's bytes. A jump to a function's own start or end may be one
    to an item or not, and the runtime's routines on bytes are translated in another way, so what doesn't have the right size is tried again."""
    for way in range(64):
        left = [f for f in functions if way == 0 or f.why and " bytes, and not " in f.why and way >> 1 < 1 << len(f.own())]
        if left: hints_by(left, tool, way)
def hints_by(functions, tool, way):
    with tempfile.TemporaryDirectory() as d:
        with open(f"{d}/in", "wb") as o:
            for f in functions: refs = list(f.references([at for k, at in enumerate(f.own()) if way >> k + 1 & 1])); f.why = None; o.write(struct.pack(f"<III{len(refs)}I", len(f.code), 0 if way & 1 else f.kind, len(refs), *refs) + f.code)
        subprocess.run([tool, f"{d}/in", f"{d}/out"], check=True); b = open(f"{d}/out", "rb").read(); at = 0
        def words():
            nonlocal at; n = struct.unpack_from("<I", b, at)[0]; r = struct.unpack_from(f"<{n}I", b, at + 4); at += 4 + 4 * n; return r
        for f in functions:
            words(); places = words(); n = struct.unpack_from("<I", b, at)[0]; at += 4 + n
            if not places: f.why = "the translator has no hint"; continue
            f.places_at = set(f.insts); f.code_end = places[f.end]
            if n != len(f.arm): f.why = f"{len(f.arm)} bytes, and not {n}"; continue
            f.literal = set(f.tables); f.arm_tables = {t: places[t] for t in f.tables}; f.cut(places); f.arm_pool = None
            if f.pool is not None:
                size = len(f.code) - f.pool; f.arm_pool = len(f.arm) - size; k = f.arm.rfind(f.code[f.pool:])
                f.arm_pool = k if k >= f.code_end else None
                if f.arm_pool is None: f.why = "its constants differ"
def work(job):
    key, f, start, widths, seconds, unlike = job; f = FUNCTIONS[f]; f.unlike = unlike; began = time.time()
    try:
        r = Piece(f, start, THERE, None); r.key(widths); out, why = r.prove(widths, seconds)
        return key, out, why, time.time() - began
    except Unknown as e: return key, None, f"UNKNOWN {e}", time.time() - began
    except (z3.Z3Exception, KeyError, TypeError, IndexError, RecursionError, prove.pyvex.errors.PyVEXError, AssertionError) as e: return key, None, f"UNKNOWN {type(e).__name__} {e}"[:200], time.time() - began
def main():
    global THERE, FUNCTIONS, IS_WHOLE
    IS_WHOLE = sys.argv[1].endswith(".whole")
    program, arm = File(sys.argv[1]), Apple(*sys.argv[2].split(":")) if ":" in sys.argv[2] else File(sys.argv[2]); there, wrong = items(program, arm); THERE = there
    count = int(sys.argv[4]) if len(sys.argv) > 4 else os.cpu_count(); store = sys.argv[5] if len(sys.argv) > 5 else None; seconds = 60; only = os.environ.get("ONLY")
    cache = {k: v for k, v in pickle.load(open(store, "rb")).items() if v[0] is not None} if store and os.path.exists(store) else {}; functions, layer, missing = [], [], []
    for name, (x, size) in program.functions.items():
        if is_runtime(name[0]) and (not IS_WHOLE or name[0] in ANOTHER): layer.append(name[0]); continue
        if name not in arm.functions: missing.append(name[0]); continue
        a, n = arm.functions[name]
        if name[0] == "_start":
            if int.from_bytes(arm.bytes(a, a + 4), "little") != FIRST: missing.append("_start's first instruction")
            a += 4; n -= 4
        functions.append(Function(name, x, a, program.bytes(x, x + size), arm.bytes(a, a + n)))
    hints([f for f in functions if not f.why], sys.argv[3]); bad = [(f.name[0], f.why) for f in functions if f.why]; good = [f for f in functions if not f.why]
    if only: good = [f for f in good if re.search(only, f.name[0])]
    # How many low bits of the 16 vector registers are alike: at each cut, where a function returns, and for all that is called by its address.
    full = (128,) * 16; at_cut = collections.defaultdict(lambda: full); returns = collections.defaultdict(lambda: full); by_x = {f.x: f for f in functions}
    lower = lambda table, k, w: table.__setitem__(k, tuple(map(min, table[k], w))) if tuple(map(min, table[k], w)) != table[k] else None
    pieces = {(f, c): Piece(f, c, there, None) for f in good for c in f.cuts if c in f.insts}; total = len(pieces); results, failed = {}, {}
    # Any function may be called by its address: all of these agree on what is alike.
    context = multiprocessing.get_context("fork"); done_at = time.time(); new = 0; rounds = 0
    follows = {}
    for f in good:
        for at, i in f.insts.items():
            if i.id == x86.X86_INS_CALL:
                to = f.target(i); follows[f, f.after[at]] = ("any",) if to is None else ("to", f.x + to)
    for f in good: f.routines = {0} | {to for i in f.insts.values() if i.id == x86.X86_INS_CALL and (to := f.target(i)) is not None and 0 < to < f.end}     # one may have others within
    by_address = {to for to in program.moved.values()} | {f.x + a for f in functions for i in f.insts.values() if (a := f.address(i)) is not None}
    FUNCTIONS = good; number = {f: k for k, f in enumerate(good)}; todo = set(pieces); taught = collections.defaultdict(set)
    with context.Pool(count) as pool:
        while todo:
            rounds += 1; ready, jobs, again = {}, {}, set()
            for f, c in todo:
                widths = at_cut[f, c]
                if (f, c) in follows: k = follows[f, c]; widths = tuple(map(min, widths, returns[k])); at_cut[f, c] = widths
                try: key = Piece(f, c, there, None).key(widths)
                except Unknown as e: failed[f, c] = f"UNKNOWN {e}"; continue
                short = hashlib.sha256(repr(key).encode()).hexdigest(); ready[f, c] = short
                if short not in cache and short not in jobs: jobs[short] = (short, number[f], c, widths, seconds if f.insts[c].id not in (x86.X86_INS_CDQ, x86.X86_INS_CQO, x86.X86_INS_DIV, x86.X86_INS_IDIV) else 900, f.unlike)     # long arithmetic
            for k, (short, out, why, took) in enumerate(pool.imap_unordered(work, jobs.values(), 4)):
                cache[short] = (out, why, took); new += 1
                if took > 60: print(f"  {took:.0f} s for a piece of {FUNCTIONS[jobs[short][1]].name[0]} at {jobs[short][2]}", flush=True)
                if time.time() - done_at > 60: done_at = time.time(); print(f"  round {rounds}: {k + 1} of {len(jobs)}", flush=True); store and pickle.dump(cache, open(store, "wb"))
            before = dict(at_cut), dict(returns)
            for (f, c), short in ready.items():
                out, why, _ = cache[short]
                if out is None:
                    failed[f, c] = why; places = {w[0] for at in pieces[f, c].inside if (w := saved(f.insts[at])) is not None and w[2]} - f.unlike
                    if why == "memory" and (places := {q for q in places if may_be_unlike(f, q)}): f.unlike |= places; again.add(f)
                    continue
                failed.pop((f, c), None); results[f, c] = short; p = Piece(f, c, there, None); widths = at_cut[f, c]; p.key(widths); names = {v: k for k, v in p.names.items()}
                for (to, inner), kept in out.items():
                    w = tuple(kept.get(k, widths[k]) for k in range(16)); last = f.insts[p.inside[-1]]; is_call = last.id == x86.X86_INS_CALL
                    if inner is not None and not (is_call and inner + c == 0): lower(at_cut, (f, inner + c), w); continue
                    if last.id == x86.X86_INS_RET:
                        for to in f.routines: lower(returns, ("to", f.x + to), w)
                        continue
                    if to is None: k = ("any",); lower(at_cut, k, w)
                    else:
                        t = f.target(last); k = ("to", f.x + (t if t is not None else 0)); g = by_x.get(k[1])
                        if inner is not None: g = f; k = ("to", f.x)
                        if g: lower(at_cut, (g, 0), w)
                    if not is_call: taught[k].add(f)     # what is jumped to at the end returns for its caller
            changed = True
            while changed:
                changed = False; old = dict(returns), dict(at_cut)
                for k, fs in taught.items():
                    for f in fs:
                        for to in f.routines: lower(returns, ("to", f.x + to), returns[k])
                for to in by_address:
                    if to in by_x: lower(at_cut, (by_x[to], 0), at_cut["any",]); lower(returns, ("any",), returns["to", to])
                changed = (dict(returns), dict(at_cut)) != old
            for k, r in follows.items(): lower(at_cut, k, returns[r])
            todo = {k for k in pieces if at_cut[k] != before[0].get(k, full) and at_cut[k] != full or k[0] in again and any((w := saved(k[0].insts[at])) is not None and w[0] in k[0].unlike for at in pieces[k].inside)}
    if store: pickle.dump(cache, open(store, "wb"))
    if os.environ.get("CUTS"): pickle.dump({(f.name, c): (w := at_cut[f, c], results.get((f, c))) for f, c in pieces}, open(os.environ["CUTS"], "wb"))
    for f in good:
        f.is_lent = any(lends(i) for i in f.insts.values())
        for at in f.insts:
            why = barriers(f, at, f.places[at], f.places[f.after[at]] if f.after[at] in f.places_at else f.code_end)
            if why: failed.setdefault((f, max(c for c in f.cuts if c <= at)), f"at {at} there isn't {why}")
    parts = {k: v for k, v in failed.items()}; whole = {f for f in good} - {f for f, _ in parts}; size = sum(len(f.code) for f in functions)
    print(f"PROVED: {len(whole)} functions of {len(functions)}, {100 * sum(len(f.code) for f in whole) / max(size, 1):.1f} % of the code; {total - len(parts)} pieces of {total}, {new} of them new, in {rounds} rounds")
    print(f"constants and variables: {'the same, with ' + str(len(program.moved)) + ' addresses' if not wrong else '; '.join(wrong[:20])}")
    print(f"the system layer, which is another: {len(layer)}")
    for f, why in bad + [(n, "is missing") for n in missing]: print("NOT COMPARED", f, why)
    for (f, c), why in sorted(parts.items(), key=lambda e: (e[0][0].name, e[0][1]))[:int(os.environ.get("SHOW", 60))]:
        print("NOT PROVED" if why.startswith("UNKNOWN") else "WRONG", f.name[0], f"at {c}: {why};", "; ".join(f"{f.insts[k].mnemonic} {f.insts[k].op_str}" for k in Piece(f, c, there, None).inside[:6]), "|", " ".join(f"{f.word(k):08x}" for a, b in Piece(f, c, there, None).ranges[:3] for k in range(a, b, 4))[:200])
    sys.exit(bool(parts or bad or missing or wrong))
if __name__ == "__main__": sys.setrecursionlimit(20000); main()
