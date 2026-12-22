# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""registers.py: proves of the bytes in compiler/backend/runtime_windows/src/blobs.rt that the routine for system calls, `dispatch.S`, comes back to its caller with
every register as it was but rax, rcx and r11, on every way through it, whatever the registers, the memory and Windows' answers are.

It follows what each register and each word of the routine's own frame holds: a register's first value, an address in a frame, or anything. Where two ways meet, only what both have is kept,
until nothing changes; so loops are covered. A call of the C code or of Windows leaves what Microsoft's x64 convention says: rbx, rbp, rdi, rsi, rsp, r12 to r15 and xmm6 to xmm15. It may change all
others, its own part of the stack, and the 32 bytes above its return address. What the routine or a call writes through another address is taken not to be in the frame, unless the address was made from rsp:
then only from there on up to the frame's part for such answers, which holds none of the caller's registers. That is checked."""
import os, re, sys
import capstone
from capstone import x86
here = os.path.dirname(os.path.abspath(__file__)); text = open(f"{here}/../../../compiler/backend/runtime_windows/src/blobs.rt").read()
code = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})\b", text[text.index("pub fn system_call"):])); MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); MD.detail = True
REGS = "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15".split() + [f"xmm{k}" for k in range(16)]
FULL = {}
for n, parts in {"rax": "eax ax al ah", "rcx": "ecx cx cl ch", "rdx": "edx dx dl dh", "rbx": "ebx bx bl bh", "rsp": "esp sp spl", "rbp": "ebp bp bpl", "rsi": "esi si sil", "rdi": "edi di dil"}.items():
    for p in [n] + parts.split(): FULL[p] = n
for k in range(8, 16):
    for p in ("", "d", "w", "b"): FULL[f"r{k}{p}"] = f"r{k}"
for k in range(16): FULL[f"xmm{k}"] = FULL[f"ymm{k}"] = f"xmm{k}"
CHANGED = "rax rcx rdx r8 r9 r10 r11 xmm0 xmm1 xmm2 xmm3 xmm4 xmm5".split(); ANY = None
SCRATCH = 0x130 - 0x1c0     # F_TMP less F_SIZE: from there up is the part for answers, counted from the frame's top
problems, returns, seen, instructions = [], 0, {}, set()
def join(a, b): return {k: v for k, v in a.items() if b.get(k) == v and v is not ANY}
def step(at, stack, s):
    """The states after one instruction: (where, stack of returns, state)."""
    global returns
    i = next(MD.disasm(code[at:at + 16], at, 1), None)
    if i is None: problems.append(f"no instruction at {at:#x}"); return []
    instructions.add(at); s = dict(s); on = at + i.size; o = i.operands; name = lambda k: FULL.get(i.reg_name(o[k].reg)) if o[k].type == x86.X86_OP_REG else None
    def address(p):
        m = p.mem; b = FULL.get(i.reg_name(m.base)) if m.base else None
        if b is None or m.index or m.segment and i.reg_name(m.segment) == "gs": return ANY
        v = s.get(b); return (v[1], v[2] + m.disp) if v and v[0] == "at" else ANY
    def get(k):
        if o[k].type == x86.X86_OP_REG: return s.get(name(k)) if o[k].size >= 8 else ANY
        if o[k].type == x86.X86_OP_MEM: a = address(o[k]); return s.get(("slot", *a, o[k].size)) if a else ANY
        return ANY
    def write(a, size):
        for k in [k for k in s if isinstance(k, tuple) and k[1] == a[0] and k[2] < a[1] + size and a[1] < k[2] + k[3]]: del s[k]
    def put(k, v):
        if o[k].type == x86.X86_OP_REG: s[name(k)] = v
        elif o[k].type == x86.X86_OP_MEM:
            a = address(o[k])
            if a: write(a, o[k].size); s["slot", *a, o[k].size] = v
    m = i.mnemonic; sp = s.get("rsp")
    if m in ("mov", "movdqu", "movdqa", "movups", "movaps", "movabs"): put(0, get(1)); return [(on, stack, s)]
    if m == "lea": a = address(o[1]); s[name(0)] = ("at", *a) if a else ANY; return [(on, stack, s)]
    if m == "xchg": a, b = get(0), get(1); put(0, b); put(1, a); return [(on, stack, s)]
    if m in ("sub", "add") and name(0) == "rsp" and o[1].type == x86.X86_OP_IMM: s["rsp"] = ("at", sp[1], sp[2] + (o[1].imm if m == "add" else -o[1].imm)) if sp and sp[0] == "at" else ANY; return [(on, stack, s)]
    if m == "and" and name(0) == "rsp": s["rsp"] = ("at", f"aligned at {at:#x}", 0); return [(on, stack, s)]
    if m == "push": s["rsp"] = ("at", sp[1], sp[2] - 8); v = get(0); write((sp[1], sp[2] - 8), 8); s["slot", sp[1], sp[2] - 8, 8] = v; return [(on, stack, s)]
    if m == "pop": v = s.get(("slot", sp[1], sp[2], 8)); s["rsp"] = ("at", sp[1], sp[2] + 8); put(0, v); return [(on, stack, s)]
    if m == "call":
        if not (sp and sp[0] == "at"): problems.append(f"{at:#x}: a call with rsp unknown"); return []
        to = o[0].imm if o[0].type == x86.X86_OP_IMM else None
        if to is not None and to < C_CODE:     # a routine of the assembly's own
            if len(stack) > 3: problems.append(f"{at:#x}: calls too deep"); return []
            s["rsp"] = ("at", sp[1], sp[2] - 8); return [(to, stack + (on,), s)]
        # What it is given of the frame: only the part for answers, or below.
        for r in ("rcx", "rdx", "r8", "r9"):
            v = s.get(r)
            if v and v[0] == "at" and v[1] == "W" and not (v[2] >= SCRATCH and v[2] < 0): problems.append(f"{at:#x}: {r} leads to {v[2]:#x} in the frame")
        write((sp[1], -1 << 20), (1 << 20) + sp[2] + 32)
        for r in CHANGED: s[r] = ANY
        for k in [k for k in s if isinstance(k, tuple) and k[1] == "W" and k[2] + k[3] > SCRATCH and k[2] < 0]: del s[k]
        return [(on, stack, s)]
    if m == "ret":
        if stack: s["rsp"] = ("at", sp[1], sp[2] + 8); return [(stack[-1], stack[:-1], s)]
        returns += 1
        if sp != ("at", "R", 0): problems.append(f"{at:#x}: it returns from another stack: {sp}")
        for r in REGS:
            if r not in ("rax", "rcx", "r11", "rsp") and s.get(r) != ("first", r): problems.append(f"{at:#x}: {r} is not as it was")
        return []
    if m == "jmp":
        if o[0].type != x86.X86_OP_IMM: return []     # a new thread's first jump, checked by the tests
        return [(o[0].imm, stack, s)]
    if capstone.CS_GRP_JUMP in i.groups: return [(on, stack, s), (o[0].imm, stack, s)]
    if m in ("ud2", "int3"): return []
    if m.startswith("rep") or m in ("stosb", "movsb", "stosq"): s["rcx"] = s["rdi"] = s["rsi"] = ANY; return [(on, stack, s)]
    for k in range(len(o)):     # anything else: what it writes may be anything
        if o[k].access & capstone.CS_AC_WRITE: put(k, ANY)
    for r in i.regs_access()[1]:
        if (n := FULL.get(i.reg_name(r))): s[n] = s[n] if n == "rsp" else ANY
    return [(on, stack, s)]
# The C code is where the first direct call without a way back into the assembly leads: `emulate`, the block's second part.
calls = [i.operands[0].imm for i in MD.disasm(code, 0) if i.mnemonic == "call" and i.operands[0].type == x86.X86_OP_IMM and i.address < 4096]; C_CODE = min(c for c in calls if c > 1200) if any(c > 1200 for c in calls) else len(code)
s = {r: ("first", r) for r in REGS}; s["rsp"] = ("at", "R", 0)
# After `xchg rsp, rcx` the stack is the thread's own, at W, which the runtime keeps for it.
todo = [(0, (), s)]
while todo:
    at, stack, s = todo.pop()
    i = next(MD.disasm(code[at:at + 16], at, 1), None)
    if i is not None and i.mnemonic == "xchg" and "rsp" in i.op_str: s = dict(s); s["rcx"] = ("at", "W", 0)
    key = at, stack; old = seen.get(key); new = {k: v for k, v in s.items() if v is not ANY} if old is None else join(old, s)
    if old is not None and new == old: continue
    seen[key] = new; todo += step(at, stack, new)
print(f"{len(instructions)} instructions of {C_CODE} bytes, {returns} times at a return: " + ("PROVED, every register but rax, rcx and r11 is as it was" if not problems and returns else "NOT PROVED"))
for p in sorted(set(problems))[:20]: print(" ", p)
sys.exit(bool(problems) or not returns)
