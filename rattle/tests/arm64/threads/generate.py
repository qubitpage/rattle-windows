#!/usr/bin/env python3
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
"""generate.py: writes ops.rt, a program with a function for each atomic operation, on each type of 1 to 8 bytes, where the atomic is behind a pointer (p), in a static (s), in a slice (i)
or in the function's own frame while others may have its address (l). barriers.py then looks for each one's barriers in the ARM64 code. Four threads count in one of them, which has to come out right."""
W=[("u8","AtomicU8"),("u16","AtomicU16"),("u32","AtomicU32"),("u64","AtomicU64"),("i8","AtomicI8"),("i16","AtomicI16"),("i32","AtomicI32"),("i64","AtomicI64"),("usize","AtomicUsize"),("bool","AtomicBool")]
o="#![dialect(Rust)]\n#![targets(\"x86_64-linux\")]\nuse std::sync::atomic::*;\nstruct Pair<A> { pad: u64, a: A }\n"
main=[]
for t,A in W:
    v="true" if t=="bool" else "3"; z="false" if t=="bool" else "0"
    num=lambda e: f"({e}) as u64"
    ops={"load":("acquire","a.load(Ordering::Acquire)"),
     "loadsc":("sc","a.load(Ordering::SeqCst)"),
     "loadrx":("rx","a.load(Ordering::Relaxed)"),
     "cmp":("x","(a.load(Ordering::Acquire) == v)"),
     "addto":("x","{ let q = a.load(Ordering::Acquire); if q == v { v } else { q } }"),
     "store":("rel","{ a.store(v, Ordering::Release); v }"),
     "storek":("rel",f"{{ a.store({v}, Ordering::Release); v }}"),
     "storez":("rel",f"{{ a.store({z}, Ordering::Release); v }}"),
     "storesc":("sc","{ a.store(v, Ordering::SeqCst); v }"),
     "storerx":("rx","{ a.store(v, Ordering::Relaxed); v }"),
     "swap":("rmw","a.swap(v, Ordering::AcqRel)"),
     "cas":("rmw","match a.compare_exchange(v, v, Ordering::AcqRel, Ordering::Acquire) { Ok(x) => x, Err(x) => x }")}
    if t!="bool": ops["add"]=("rmw","a.fetch_add(v, Ordering::AcqRel)"); ops["wide"]=("x","(a.load(Ordering::Acquire) as i64 + 1)")
    ops["or"]=("rmw","a.fetch_or(v, Ordering::AcqRel)")
    o+=f"#[inline(never)] fn share_{t}(a: &{A}) {{ a.fetch_or({z}, Ordering::AcqRel); }}\n"
    o+=f"static S_{t.upper()}: {A} = {A}::new({z});\n"
    for n,(k,e) in ops.items():
        o+=f"#[inline(never)] fn p_{n}_{t}(a: &{A}, v: {t}) -> u64 {{ {num(e)} }}\n"
        o+=f"#[inline(never)] fn s_{n}_{t}(v: {t}) -> u64 {{ let a = &S_{t.upper()}; {num(e)} }}\n"
        o+=f"#[inline(never)] fn i_{n}_{t}(b: &[{A}], k: usize, v: {t}) -> u64 {{ let a = &b[k]; {num(e)} }}\n"
        o+=f"#[inline(never)] fn l_{n}_{t}(v: {t}) -> u64 {{ let x = Pair {{ pad: 9, a: {A}::new({z}) }}; share_{t}(&x.a); let r = {{ let a = &x.a; {num(e)} }}; share_{t}(&x.a); r + x.pad }}\n"
        main.append(f"n += p_{n}_{t}(&S_{t.upper()}, {v}) + s_{n}_{t}({v}) + i_{n}_{t}(&[{A}::new({z}), {A}::new({v})], 1, {v}) + l_{n}_{t}({v});")
o+="fn main() { let mut n = 0u64; let c = AtomicU64::new(0);\nstd::thread::scope(|s| { for _ in 0..4 { s.spawn(|| { for _ in 0..200000 { p_add_u64(&c, 1); p_cas_u32(&S_U32, 0); } }); } });\nprintln!(\"{}\", c.load(Ordering::SeqCst));\n"+"\n".join(main)+"\nprintln!(\"{n}\"); }\n"
open("ops.rt","w").write(o)
