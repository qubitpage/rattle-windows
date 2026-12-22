#!/usr/bin/env python3
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""barriers.py DISASSEMBLY...: takes `aarch64-linux-gnu-objdump -d --no-show-raw-insn` of what generate.py's program became, and says which of its functions lack a barrier of their atomic operation."""
import re,sys
def funcs(f):
    n=None; r={}
    for l in open(f):
        m=re.match(r'^[0-9a-f]+ <(.*)>:',l)
        if m: n=m[1]; r.setdefault(n,[]); continue
        m=re.match(r'^\s*[0-9a-f]+:\t(.*?)\s*(//.*)?$',l)
        if m and n: r[n].append(m[1].replace('\t',' '))
    return r
SZ={'u8':1,'i8':1,'bool':1,'u16':2,'i16':2,'u32':4,'i32':4,'u64':8,'i64':8,'usize':8}
def width(op,reg):
    if op.endswith('b'): return 1
    if op.endswith('h'): return 2
    if op=='ldrsw': return 4
    return 8 if reg[0]=='x' else 4
for f in sys.argv[1:]:
    F=funcs(f); n=bad=0; why={}
    for name,b in F.items():
        m=re.match(r'ops::([psil])_(\w+?)_(\w+)$',name)
        if not m: continue
        n+=1; pl,op,t=m.groups(); w=SZ[t]; p=[]
        ld=[k for k,i in enumerate(b) if not i.startswith('ldrsw x15, [x17]') and (q:=re.match(r'(ldu?r\w*) (\w+), \[(\w+)',i)) and width(q[1],q[2])==w]
        st=[k for k,i in enumerate(b) if (q:=re.match(r'(stu?r\w*) (\w+), \[(\w+)',i)) and width(q[1],q[2])==w]
        ok=lambda k:b[k+1]=='dmb ishld'
        far=lambda k:'[x28' not in b[k]
        if op in('load','loadsc','loadrx','cmp','addto','wide'):
            if pl=='l': good=any(ok(k) for k in ld)
            else: good=any(ok(k) for k in ld if far(k)) and all(ok(k) for k in ld if far(k))
        elif op.startswith('store'):
            pre=lambda k:'dmb ish' in b[max(0,k-3):k]
            if pl=='l': good=any(pre(k) for k in st) or any('xr' in i and i[:2]=='st' for i in b)
            else: good=(any(pre(k) for k in st if far(k)) and all(pre(k) for k in st if far(k))) or any('xr' in i and i[:2]=='st' for i in b)
            if op=='storesc' : good=good and any('xr' in i and i[:2]=='st' or 'stlxr' in i for i in b)
        else:
            e=[k for k,i in enumerate(b) if 'xr' in i and i[:2]=='st' or 'stlxr' in i]
            good=bool(e) and 'dmb ish' in b[:e[0]] and 'dmb ish' in b[e[-1]:]
        if not good: bad+=1; why.setdefault((pl,op),[]).append(t)
    print(f,n,'functions',bad,'without barriers'); [print('  ',k,v) for k,v in why.items()]
