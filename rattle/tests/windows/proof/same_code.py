# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""same_code.py LINUX WINDOWS: compares the machine code of a program for Windows with that of the same program for Linux, whose
functions' names and places its symbol table has.

For each function it asks that the bytes are the same, but for the distances to other items, and that each distance leads to the
same item in both: to the start of the same function or to the same place in it, to equal constants, or to the same
variable, with the same value at the start. So if a theorem covers the Linux program, the code of each function that is SAME is the code of the theorem. What isn't
is named: the system layer, and what calls it. That the linker's file is loaded as it says, and the system layer, stay unproved."""
import bisect, struct, sys, capstone, pefile
from elftools.elf.elffile import ELFFile
MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); MD.detail = True; MD.skipdata = True
linux, windows = ELFFile(open(sys.argv[1], "rb")), pefile.PE(sys.argv[2]); base = windows.OPTIONAL_HEADER.ImageBase
def elf_bytes(a, n):
    for s in linux.iter_segments("PT_LOAD"):
        o = a - s["p_vaddr"]
        if 0 <= o < s["p_memsz"]: d = s.data()[o:o + n]; return d + bytes(n - len(d))
def pe_bytes(a, n):
    try: d = windows.get_data(a, n)
    except pefile.PEFormatError: d = b""        # zeros, which no file has
    return d + bytes(n - len(d))
symbols = sorted((s["st_value"], s["st_size"], s.name, s["st_info"]["type"]) for s in linux.get_section_by_name(".symtab").iter_symbols() if s["st_size"])
functions = [s for s in symbols if s[3] == "STT_FUNC"]; text = linux.get_section_by_name(".text"); T0, T1 = text["sh_addr"], text["sh_addr"] + text["sh_size"]
# What lies between two functions and isn't padding is code without a name.
between, at = [], T0
for f in functions + [(T1, 0, "", "")]:
    rest = elf_bytes(at, f[0] - at); first = next((k for k in range(-at % 16, len(rest), 16) if rest[k] != 0xcc), None)
    if first is not None: between.append((at + first, len(rest.rstrip(b"\xcc")) - first, f"(no name, at {at + first:#x})", "STT_FUNC"))
    at = f[0] + f[1]
functions = sorted(functions + between)
sections = {s.Name.rstrip(b"\0").decode(): (s.VirtualAddress, s.VirtualAddress + s.Misc_VirtualSize) for s in windows.sections}; W0, W1 = sections[".text"]
DATA = linux.get_section_by_name(".data")["sh_addr"] if linux.get_section_by_name(".data") else linux.get_section_by_name(".bss")["sh_addr"]
data = linux.get_section_by_name(".data"); DATA_END = data["sh_addr"] + data["sh_size"] if data else DATA
def fields(code, everywhere=False):
    """Where a distance is in the code: its offset, and the offset that it counts from. A function may have tables and constants at its
    end, which aren't instructions, so this gives one answer for each place where they may begin: one that an instruction takes the
    address of, one after padding, or, if that isn't enough, one after an instruction that nothing follows. Any of them will do: what an answer leaves out has to be the same byte for byte."""
    answers, ends, seen = [], [len(code)] + [k for k in range(4, len(code), 4) if code[k - 1] == 0xcc != code[k]], set()
    while ends:
        end = ends.pop(0); out = []
        if end in seen: continue
        seen.add(end)
        for i in MD.disasm(code[:end], 0):
            if i.id == 0: continue
            if everywhere and end == len(code) and (capstone.CS_GRP_RET in i.groups or i.mnemonic in ("jmp", "ud2")): ends.append((i.address + i.size + 3) & -4)
            rip = [o for o in i.operands if o.type == capstone.x86.X86_OP_MEM and o.mem.base == capstone.x86.X86_REG_RIP]
            if i.disp_size == 4 and rip: out.append((i.address + i.disp_offset, i.address + i.size))
            elif i.imm_size == 4 and (capstone.CS_GRP_JUMP in i.groups or capstone.CS_GRP_CALL in i.groups): out.append((i.address + i.imm_offset, i.address + i.size))
            if rip and i.id == capstone.x86.X86_INS_LEA:
                to = i.address + i.size + rip[0].mem.disp
                if i.address < to < end and to not in seen and to not in ends: ends.append(to)
        answers.append((end, out))
    return [out for _, out in sorted(answers)]
def alike(code, other, holes):
    a, b = bytearray(code), bytearray(other)
    for h, _ in holes: a[h:h + 4] = b[h:h + 4] = b"\0\0\0\0"
    return a == b
# First the places: each function follows the one before, or is looked for further on.
place, codes, after = {}, {}, W0
named = [f for f in functions if f not in between]
for at, size, name, _ in named:
    code = elf_bytes(at, size); holes = fields(code); codes[at] = (code, holes); start = (after + 15) & -16
    for shift in range(0, 0x10000, 16):
        if start + shift + size <= W1 and any(alike(code, pe_bytes(start + shift, size), h) for h in holes): place[at] = start + shift; after = start + shift + size; break
# What has no name is where it was beside its neighbour that has one.
for at, size, name, _ in between:
    beside = max((f[0] for f in named if f[0] < at and f[0] in place), default=None) or min(place); code = elf_bytes(at, size); codes[at] = (code, fields(code)); b = place[beside] + at - beside
    if W0 <= b and b + size <= W1: place[at] = b      # these are tables of numbers and distances, compared below
def elf_relocations():
    """Where the loader puts an address, and which."""
    d = linux.get_section_by_name(".rela.dyn"); d = d.data() if d else b""
    return [(at, to) for at, kind, to in struct.iter_unpack("<QQQ", d) if kind == 8]
def pe_relocations():
    """The same table, which the start of our system layer goes through."""
    d = pe_bytes(sections[".rdata"][0], sections[".rdata"][1] - sections[".rdata"][0]); out = []
    for at, kind, to in struct.iter_unpack("<QQQ", d[:len(d) // 24 * 24]):
        if kind != 8: return out
        out.append((at, to))
    return out
moved = {at for at, _ in elf_relocations()}; variables = [(s[0], s[0] + s[1], s[2]) for s in symbols if s[0] >= DATA]
bss = next((x["sh_addr"] for x in linux.iter_sections() if x.name == ".bss"), DATA_END)
ends = [(DATA, DATA, "")] + sorted(variables + [(DATA_END, bss, "")]) + [(max(v[1] for v in variables),) * 2 + ("",)]
variables = sorted(variables + [(p[1], q[0], f"(no name, at {p[1]:#x})") for p, q in zip(ends, ends[1:]) if p[1] < q[0]]); forth, constants = {}, {}
def variable(a, b):
    """The same place in the same variable, which has to have the same value at the start, but for its addresses, which are compared below."""
    found = next((v for v in variables if v[0] <= a < v[1]), None)
    if not found: return False
    start, end, name = found; there = b - (a - start)
    if start in forth: return forth[start] == there
    if there < sections[".data"][0]: return False
    # What a variable holds at the start, all of it: what is not in the file is zero.
    size = min(end, DATA_END) - start; p, q = bytearray(elf_bytes(start, size) if size > 0 else b""), bytearray(pe_bytes(there, max(size, 0)))
    for k in range(-start % 8, len(p), 8):
        if start + k in moved: p[k:k + 8] = q[k:k + 8] = bytes(8)
    if p != q or size < end - start and any(pe_bytes(there + max(size, 0), min(end - start - max(size, 0), 1 << 16))): return False
    forth[start] = there; return True
RODATA = next(((x["sh_addr"], x["sh_addr"] + x["sh_size"]) for x in linux.iter_sections() if x.name == ".rodata"), (0, 0))
def matches(a, b):
    """Equal constants, or the same variable."""
    if a >= DATA: return variable(a, b)
    # How far it goes is known when all of them are.
    if a in constants: return constants[a] == b
    if not RODATA[0] <= a < RODATA[1] or not sections[".rdata"][0] <= b < sections[".rdata"][1] or elf_bytes(a, 1) != pe_bytes(b, 1): return False
    constants[a] = b; return True
starts = [f[0] for f in functions]
def owner(a): k = bisect.bisect_right(starts, a) - 1; return functions[k] if k >= 0 and a < functions[k][0] + functions[k][1] else None
def leads(a, b):
    """Whether two addresses are of the same item, or None if that has other code in the system layer."""
    if T0 <= a < T1:
        f = owner(a)
        if f and f[0] in place: return b - place[f[0]] == a - f[0]
        return None if W0 <= b < W1 else False
    return matches(a, b)
begins = set(starts) | moved | {v[0] for v in variables} | {s[0] for s in symbols}
def table(at, size):
    """The first byte that differs and is of no distance to the same item."""
    p, q = codes[at][0], pe_bytes(place[at], size); k = 0
    lead = lambda s: (at + s + struct.unpack_from("<i", p, s)[0], place[at] + s + struct.unpack_from("<i", q, s)[0])
    while k < size:
        if p[k] == q[k]: k += 1; continue
        near = range(max(k - 3, 0), min(k + 1, size - 3)); known = lambda s: lead(s)[0] < DATA or any(v[0] in forth and v[0] <= lead(s)[0] < v[1] for v in variables)
        for s in sorted(near, key=lambda s: not known(s)):
            # What only looks like a distance seldom leads to where something starts.
            if lead(s)[0] in begins and leads(*lead(s)) is not False: k = s + 4; break
        else: return k
def called(at, size, holes):
    """What is wrong with these distances in a function, or which of the system layer it calls."""
    why = None
    for h, end in holes:
        a = at + end + struct.unpack_from("<i", codes[at][0], h)[0]; b = place[at] + end + struct.unpack_from("<i", pe_bytes(place[at] + h, 4))[0]
        # A jump that never runs may lead to the end.
        ok = a == at + size and b == place[at] + size or leads(a, b)
        if ok is None: f = owner(a); why = why or f"calls {f[2] if f else hex(a)}"
        elif not ok: return f"leads elsewhere at {h}: {hex(a)} and {hex(b)}"
    return why
def answers(at): yield from codes[at][1]; yield from fields(codes[at][0], True)
same, layer, other = [], [], []
for at, size, name, _ in named + between:
    if at not in place: other.append((name, "its code differs")); continue
    why = "differs"
    for holes in answers(at):
        if not alike(codes[at][0], pe_bytes(place[at], size), holes): continue
        before = forth.copy(), constants.copy(); why = called(at, size, holes)
        if why is None or why.startswith("calls"): break
        forth, constants = before
    if name.startswith("(no name") and why and not why.startswith("calls"): k = table(at, size); why = None if k is None else f"differs at {k}"
    (same if why is None else layer if why.startswith("calls") else other).append((name, why))
ours, theirs = elf_relocations(), pe_relocations()
if len(ours) != len(theirs): other.append(("the addresses in variables", f"{len(ours)} and {len(theirs)}"))
for (a, to), (b, there) in zip(ours, theirs):
    if not variable(a, b) or leads(to, there) is False: other.append((f"the address at {a:#x}", f"{to:#x} and {there:#x}"))
# A constant goes up to the next one that something leads to, or to the end of its section.
reached = sorted(constants)
for a, n in zip(reached, reached[1:] + [None]):
    end = min([x["sh_addr"] + x["sh_size"] for x in linux.iter_sections() if x["sh_addr"] <= a < x["sh_addr"] + x["sh_size"]] + ([n] if n else []))
    if elf_bytes(a, end - a) != pe_bytes(constants[a], end - a): other.append((f"the constant at {a:#x}", "differs"))
# The runtime's own have the size that it gives them.
its = [n for start, _, n in variables if start in forth and n.startswith("_") and "::" not in n and "." not in n]
used = sorted((there, there + (1 if n in its else end - start)) for start, end, n in variables if start in forth for there in [forth[start]])
if any(p[1] > q[0] for p, q in zip(used, used[1:])): other.append(("two variables", "one place"))
total = sum(f[1] for f in functions); size_of = {f[2]: f[1] for f in functions}
print(f"SAME: {len(same)} functions of {len(functions)}, {sum(size_of[n] for n, _ in same) * 100 // total} % of the code")
print(f"the same code, which calls the system layer: {len(layer)}:", ", ".join(f"{n} ({w})" for n, w in layer))
print(f"the same variables: {len(forth) - len(its)}, and {len(ours)} addresses in them; the system layer's: {' '.join(its)}")
if "-v" in sys.argv: print("PLACES", [(place[at], size) for at, size, n, _ in functions if n in {n for n, _ in same + layer}])
# The program's items have a path, and the runtime's have none.
runtime = [n for n, _ in other if n.startswith("_") and "::" not in n]; other = [(n, w) for n, w in other if n not in runtime]
print(f"the system layer, which is another: {len(runtime)}:", " ".join(runtime))
print(f"DIFFERENT: {len(other)}:", ", ".join(f"{n} ({w})" for n, w in other))
sys.exit(bool(other))
