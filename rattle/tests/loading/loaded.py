# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""loaded.py FILE [MEMORY AFTER]: checks that a system puts a program in memory as its linker meant it, for an .exe or an ELF file of either processor.

1. The file meets each rule that the format's documents have for what the linker writes: Microsoft's "PE Format" for Windows, and gABI 4.1
   and Linux's `load_elf_binary` for ELF. What is said of an address, a size or a table is checked, and that nothing overlaps.
2. From these rules alone it makes the memory that the system has to make: which bytes are where, what is zero, what may be written or run,
   and where the system writes addresses of its own.
3. The program itself then adds the address where it is to each pointer in its variables. Valgrind's model of the processor and Z3 prove, for any
   address and any list, that the loop does that for one entry and goes to the next; the list is checked: each entry is a word in the variables, only once, and leads into the
   program. So after the loop each pointer is right, and nothing else has changed.
4. MEMORY and AFTER are what `memory.ps1` (Windows) or `memory.py` (Linux) read from a real process: before its first instruction, and
   after that loop. They have to be what 2 and 3 say, byte for byte, with the rights of each page."""
import json, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../arm64/proof"))
PAGE = 4096; path = sys.argv[1]; b = open(path, "rb").read(); wrong = []; checks = 0
def rule(holds, what):
    global checks
    checks += 1
    if not holds: wrong.append(what)
u16, u32, u64 = (lambda at, f=f: struct.unpack_from(f, b, at)[0] for f in ("<H", "<I", "<Q"))
def text(at): return b[at:b.index(0, at)]
parts, theirs = [], {}     # (where, how long, bytes from the file, rights), and where the system writes: what
def windows():
    pe = u32(0x3c); rule(b[:2] == b"MZ" and pe % 8 == 0 and b[pe:pe + 4] == b"PE\0\0", "the signatures"); coff, o = pe + 4, pe + 24
    machine, count, size, flags = u16(coff), u16(coff + 2), u16(coff + 16), u16(coff + 18); rule(machine == 0x8664, "the processor"); rule(flags & 0x22 == 0x22 and not flags & 0x2001, "an executable, which may be at any address")
    rule(u16(o) == 0x20b, "PE32+"); directories = u32(o + 108); rule(directories == 16 and size == 112 + 8 * directories, "the optional header's size")
    align, file_align, image, headers, base = u32(o + 32), u32(o + 36), u32(o + 56), u32(o + 60), u64(o + 24); entry = u32(o + 16); table = o + size
    rule(align >= file_align and align >= PAGE and align & align - 1 == 0, "SectionAlignment"); rule(512 <= file_align <= 65536 and file_align & file_align - 1 == 0, "FileAlignment"); rule(base % 65536 == 0, "ImageBase")
    rule(headers % file_align == 0 and table + 40 * count <= headers, "SizeOfHeaders"); rule(u32(o + 52) == 0 and u32(o + 104) == 0, "the reserved fields"); rule(u16(o + 68) in (2, 3), "the subsystem")
    kind = u16(o + 70); rule(kind & 0x160 == 0x160 and not kind & 0x308f, "DllCharacteristics: any address, no execution of data"); rule(u64(o + 72) == u64(o + 80), "the stack is committed")
    parts.append((0, headers, b[:headers], "r")); after = headers; at_file = headers; names = {}
    for k in range(count):
        s = table + 40 * k; name = b[s:s + 8].rstrip(b"\0").decode(); size, at, raw, off = (u32(s + 8 + 4 * j) for j in range(4)); f = u32(s + 36)
        rule(at == after and at % align == 0, f"{name} follows the one before"); rule(size > 0 and raw % file_align == 0 and off % file_align == 0 and off + raw <= len(b), f"{name} is in the file"); rule(raw <= size + file_align - 1, f"{name} is no longer than its memory")
        rule(off >= at_file, f"{name} comes later in the file"); at_file = off + raw; rights = "r" * bool(f & 0x40000000) + "w" * bool(f & 0x80000000) + "x" * bool(f & 0x20000000); rule("r" in rights and not ("w" in rights and "x" in rights), f"{name} isn't both written and run")
        rule(not f & 0x1f000000 - 0x01000000 and all(u32(s + j) == 0 for j in (24, 28, 32)), f"{name} has no relocations"); parts.append((at, size, b[off:off + raw][:size], rights)); names[name] = (at, size, off); after = at + -(-size // align) * align
    rule(image == after and image % align == 0, "SizeOfImage"); rule(b[at_file:].strip(b"\0") == b"", "nothing else is in the file")
    def place(at, n=1): return next((off + at - a for a, size, off in names.values() if a <= at and at + n <= a + size), None)
    rule(any(a <= entry < a + len(d) and "x" in r for a, _, d, r in parts), "the entry is in the code"); used = {k: (u32(o + 112 + 8 * k), u32(o + 116 + 8 * k)) for k in range(directories)}
    rule(all(v == (0, 0) for k, v in used.items() if k not in (1, 12)), "only imports in the directories"); d, n = used[1]; iat, iat_size = used[12]; taken = []; p = place(d, n); k = 0
    while u32(p + 20 * k + 12):
        lookup, stamp, chain, dll, address = (u32(p + 20 * k + 4 * j) for j in range(5)); rule(stamp == 0 and chain == 0, "an import that isn't bound"); dll = text(place(dll)).decode("ascii"); j = 0
        while (e := u64(place(lookup + 8 * j, 8))):
            rule(e == u64(place(address + 8 * j, 8)), "the address table is a copy of the lookup table"); rule(e >> 31 == 0 and e % 2 == 0, "an import by name"); name = text(place(e) + 2).decode("ascii"); rule(name.isidentifier() or name.isalnum(), f"the name {name}")
            rule(iat <= address + 8 * j and address + 8 * j + 8 <= iat + iat_size, "the address is in the address table"); theirs[address + 8 * j] = (dll, name); j += 1
        rule(u64(place(address + 8 * j, 8)) == 0, "a null ends the addresses"); taken.append((address, address + 8 * j + 8)); k += 1
    rule(20 * (k + 1) <= n and b[p + 20 * k:p + 20 * k + 20] == bytes(20), "a null ends the DLLs"); taken.sort(); rule(all(x[1] <= y[0] for x, y in zip(taken, taken[1:])), "the DLLs' addresses don't overlap"); rule(len(set(theirs)) == iat_size // 8 - k, "each address in the table is one function's")
    return entry, image
def linux():
    arm = u16(18) == 183; rule(b[:7] == b"\x7fELF\2\1\1" and u16(16) == 3 and u16(18) in (62, 183), "ELF of 64 bits, at any address"); entry, at, count = u64(24), u64(32), u16(56); rule(u16(54) == 56, "the size of a segment's record"); last, loads = 0, 0; page = 16384 if arm else PAGE
    for k in range(count):
        s = at + 56 * k; kind, f = u32(s), u32(s + 4); off, where, _, raw, size, align = struct.unpack_from("<6Q", b, s + 8); rights = "r" * bool(f & 4) + "w" * bool(f & 2) + "x" * bool(f & 1)
        rule(kind != 3, "no interpreter")
        if kind == 0x6474e551: rule("x" not in rights, "the stack isn't run")
        if kind != 1: continue
        rule(align >= page and align & align - 1 == 0 and where % align == off % align, "a segment's alignment"); rule(raw <= size and off + raw <= len(b), "a segment is in the file"); rule(where // page >= last, "segments are in order and share no page"); rule("r" in rights and not ("w" in rights and "x" in rights), "nothing is both written and run")
        # The system maps whole pages of the file, and clears the rest of the last one where there are zeros to come.
        start = where // page * page; d = b[off - (where - start):off + raw]; tail = b[off + raw:off - (where - start) + -(-(where - start + raw) // page) * page] if size == raw else b""
        parts.append((start, size + where - start, d + tail, rights)); last = -(-(where + size) // page); loads += 1
    rule(loads > 0 and any(a <= entry < a + n and "x" in r for a, n, _, r in parts), "the entry is in the code"); return entry, last * page
is_windows = b[:2] == b"MZ"; entry, image = windows() if is_windows else linux(); page = PAGE if is_windows or u16(18) == 62 else 16384
memory = bytearray(image); rights = [""] * (image // PAGE)
for at, size, d, r in parts:
    memory[at:at + len(d)] = d
    for k in range(at // PAGE, -(-(at + size) // PAGE)): rights[k] = r     # what a system with larger pages gives beyond that holds nothing
def code_at(at, n): return bytes(memory[at:at + n])
# ---------------------------------------------------------------- the program's own pointers
import prove, z3; from prove import A, AO, TO, NAMES, V, X, XO
is_arm = not is_windows and u16(18) == 183; arch = A if is_arm else X
def loop():
    """Finds the loop, proves it, and gives the list's place and the first instruction after it."""
    regions = [(at, d) for at, _, d, r in parts if "x" in r]
    body = bytes.fromhex("483bf70f8419000000488b06488b4e104803c34803cb4889084883c618")
    if not is_arm:
        at = next(a + k for a, d in regions if (k := d.find(body)) >= 0); head = at     # cmp, je
    else:
        head = None
        for a, d in regions:
            for k in range(0, len(d) - 40, 4):
                w = struct.unpack_from("<12I", d, k)
                if w[0] == 0xeb04007f and w[1] >> 24 == 0x54 and 0xf9400060 in w[2:4]: head = a + k; break     # cmp x3, x4; b.eq; ldr x0, [x3]
    code = code_at(head, 160); base, p, q = z3.BitVecs("base entry end", 64); prove.IS_LINKED = True; prove.FROM_TABLE = lambda at, size: None; prove.TABLE = lambda s, to: None; trace = []
    prove.INSTEAD = None; regs = prove.collections.defaultdict(lambda: V(0, 256)); s = prove.State(regs, prove.M0, z3.BoolVal(True))
    put = lambda n, v: s.put(AO[TO[NAMES.index(n)]] if is_arm else XO[n], v); get = lambda s, n: s.get(AO[TO[NAMES.index(n)]] if is_arm else XO[n], 64)
    for k, n in enumerate(NAMES): put(n, {"rbx": base, "rsi": p, "rdi": q}.get(n, z3.BitVec(n, 64)))
    if is_arm:
        for k in range(31):
            if k not in TO: s.put(AO[k], z3.BitVec(f"left_x{k}", 64))
    s.put(arch.registers["cc_op"][0], V(0, 64)); size = None
    class Stop:
        def __contains__(_, pc): return pc == prove.BASE or not prove.BASE <= pc < prove.BASE + (len(body) + 5 if not is_arm else 160) or pc - prove.BASE == size
    if is_arm:     # it ends where its branch goes back
        size = next(4 * k + 4 for k in range(3, 40) if (w := struct.unpack_from("<I", code, 4 * k)[0]) >> 26 == 5 and (w & 0x3ffffff ^ 1 << 25) - (1 << 25) == -k)
    prove.STOP = Stop(); ends = prove.run(arch, code, s, 200); word = lambda at: prove.join([z3.Select(prove.M0, at + k) for k in range(8)]); solver = z3.Solver(); back = out = None
    def proved(claim, *given): solver.push(); solver.add(*given, z3.Not(claim)); r = solver.check(); solver.pop(); return r == z3.unsat
    for e in ends:
        if e.pc.as_long() == prove.BASE: back = e
        else: out = e
    at, value = base + word(p), base + word(p + 16); stored = prove.M0
    for k in range(8): stored = z3.Store(stored, at + k, z3.Extract(8 * k + 7, 8 * k, value))
    any_place = z3.BitVec("any", 64)
    rule(len(ends) == 2 and proved(back.c == (p != q)) and proved(out.c == (p == q)), "the loop ends with the list"); rule(proved(z3.Select(back.m, any_place) == z3.Select(stored, any_place)) and z3.eq(out.m, prove.M0), "the loop writes the pointer and nothing else")
    rule(proved(z3.And(get(back, "rsi") == p + 24, get(back, "rdi") == q, get(back, "rbx") == base)), "the loop goes to the next entry"); return head, head + out.pc.as_long() - prove.BASE
head, after = loop()
def addresses():
    """What the three instructions before the loop put in rbx, rsi and rdi."""
    if not is_arm:
        at = head - 21; r = {}
        for k in range(3): c = code_at(at + 7 * k, 7); r[c[:3].hex()] = at + 7 * k + 7 + struct.unpack("<i", c[3:])[0]
        return r["488d1d"], r["488d35"], r["488d3d"]
    r, at = {}, head
    while len(r) < 3:
        at -= 4; w, n, m = struct.unpack("<3I", code_at(at, 12)); d = w & 31
        if d not in (19, 3, 4) or d in r: continue
        if w & 0x9f000000 == 0x90000000: pages = ((w >> 5 & 0x7ffff) << 2 | w >> 29 & 3) ^ 1 << 20; r[d] = ((at >> 12) + pages - (1 << 20) << 12) + (n >> 10 & 0xfff)
        if w & 0x9f000000 == 0x10000000: to = at + ((((w >> 5 & 0x7ffff) << 2 | w >> 29 & 3) ^ 1 << 20) - (1 << 20)); r[d] = to + struct.unpack("<i", code_at(to, 4))[0] if n == 0xb980000f | d << 5 else to
    return r[19], r[3], r[4]
zero, first, end = addresses(); rule(zero == 0, "rbx has the program's address"); rule(first % 8 == 0 and first <= end and (end - first) % 24 == 0 and "w" not in rights[first // PAGE], "the list"); moved = {}
for at in range(first, end, 24):
    where, kind, to = struct.unpack("<3Q", code_at(at, 24)); rule(where % 8 == 0 and where + 8 <= image and rights[where // PAGE] == "rw", f"{where:#x} is a word that can be written"); rule(where not in moved and where not in theirs, f"{where:#x} is there once"); rule(to < image and rights[to // PAGE] != "", f"{to:#x} is in the program"); moved[where] = to
print(f"{os.path.basename(path)}: {checks} rules, {len(wrong)} broken; {len(parts)} parts, {len(theirs)} imports, {len(moved)} pointers, whose loop at {head:#x} is proved")
# ---------------------------------------------------------------- a real process
def compare(dump, is_after):
    info = json.load(open(dump + ".json")); base = info["base"]; real = open(dump, "rb").read(); want = bytearray(memory); skip = set(); rule(base % 65536 == 0 or not is_windows, "the program's address"); rule(len(real) == image, f"{len(real)} bytes were read, and not {image}")
    if is_windows: want[u32(0x3c) + 48:u32(0x3c) + 56] = struct.pack("<Q", base)     # Windows writes where it put the program in its header
    found = {int(k): tuple(v) for k, v in info.get("imports", {}).items()}
    for at, (dll, name) in theirs.items(): rule(at in found and found[at] == struct.unpack_from("<Q", real, at), f"{name} has its address"); want[at:at + 8] = real[at:at + 8]
    if is_after:
        for at, to in moved.items(): want[at:at + 8] = struct.pack("<Q", base + to)
    differs = [k for k in range(0, image, 8) if real[k:k + 8] != want[k:k + 8]]; own = [k for k in differs if is_after and rights[k // PAGE] == "rw" and k not in moved]
    rule(set(differs) == set(own), f"{len(set(differs) - set(own))} words differ, the first at {hex(min(set(differs) - set(own), default=0))}"); r = info["rights"]
    rule(all(r[k].replace("c", "w") == rights[k] for k in range(len(rights)) if rights[k]), "the rights of the pages: " + str([(k, r[k], rights[k]) for k in range(len(rights)) if rights[k] and r[k].replace("c", "w") != rights[k]][:4]))
    print(f"  a real process, {'after the loop' if is_after else 'before its first instruction'}, at {base:#x}: {image} bytes, " + (f"the same but for {len(own)} words that the start of the program sets" if is_after else "the same" if not differs else f"{len(differs)} words differ"))
for k, dump in enumerate(sys.argv[2:4]): compare(dump, k == 1)
if not sys.argv[2:]: json.dump({"after": after, "image": image, "imports": {str(k): v for k, v in theirs.items()}}, open(path + ".plan", "w"))
for w in wrong[:20]: print("  BROKEN:", w)
sys.exit(bool(wrong))
