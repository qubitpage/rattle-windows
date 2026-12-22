// Copyright 2026 Qubitpage
// SPDX-License-Identifier: Apache-2.0
//
// ARM64 code between translated code and C's. Translated code has its stack at x28, where a call pushes its return address,
// its thread locals in x22 and its stack's limit in x23. It leaves x24 to x27 alone. C has its stack at sp, which a signal's
// handler also uses. So while our code runs, sp is where nothing of ours lies: see `settle`.
//
// build.sh writes each routine between its two labels into ../hosted/src/arm64_code.rt.
        .text

// The function in x20, with C's frame at x21 (see ../targets/src/other.rt).
call_foreign:
        ldr     x24, [x28], #8
        mov     x25, sp
        ldp     x0, x1, [x21]
        ldp     x2, x3, [x21, #16]
        ldp     x4, x5, [x21, #32]
        ldp     x6, x7, [x21, #48]
        ldr     x8, [x21, #64]
        ldp     d0, d1, [x21, #80]
        ldp     d2, d3, [x21, #96]
        ldp     d4, d5, [x21, #112]
        ldp     d6, d7, [x21, #128]
        add     x16, x21, #144
        mov     sp, x16
        blr     x20
        mov     sp, x25
        stp     x0, x1, [x21]
        stp     d0, d1, [x21, #80]
        stp     d2, d3, [x21, #96]
        br      x24
call_foreign_end:

// x17 has one of libc's functions, and rdi, rsi, rdx and rcx (x4, x3, x2 and x1) its arguments.
call_libc:
        ldr     x24, [x28], #8
        mov     x25, sp
        mov     sp, x28
        mov     x9, x1
        mov     x0, x4
        mov     x1, x3
        mov     x3, x9
        blr     x17
        mov     sp, x25
        br      x24
call_libc_end:

// Below the limit, where a function of C's may run, but never while our code does.
settle:
        sub     x16, x23, #1, lsl #12
        sub     x16, x16, #256
        and     x16, x16, #~15
        mov     sp, x16
        ldr     x16, [x28], #8
        br      x16
settle_end:

        .macro  save
        stp     x29, x30, [sp, #-160]!
        stp     x19, x20, [sp, #16]
        stp     x21, x22, [sp, #32]
        stp     x23, x24, [sp, #48]
        stp     x25, x26, [sp, #64]
        stp     x27, x28, [sp, #80]
        stp     d8, d9, [sp, #96]
        stp     d10, d11, [sp, #112]
        stp     d12, d13, [sp, #128]
        stp     d14, d15, [sp, #144]
        .endm
        .macro  restore
        ldp     x19, x20, [sp, #16]
        ldp     x21, x22, [sp, #32]
        ldp     x23, x24, [sp, #48]
        ldp     x25, x26, [sp, #64]
        ldp     x27, x28, [sp, #80]
        ldp     d8, d9, [sp, #96]
        ldp     d10, d11, [sp, #112]
        ldp     d12, d13, [sp, #128]
        ldp     d14, d15, [sp, #144]
        ldp     x29, x30, [sp], #160
        .endm

// C called a function of ours. x9 has its body and x11 `_enter`, which calls r11 (x8) with r10 (x7) at the frame that is made here.
from_foreign:
        save
        add     x10, sp, #160
        sub     sp, sp, #144
        stp     x0, x1, [sp]
        stp     x2, x3, [sp, #16]
        stp     x4, x5, [sp, #32]
        stp     x6, x7, [sp, #48]
        stp     x8, x10, [sp, #64]
        stp     d0, d1, [sp, #80]
        stp     d2, d3, [sp, #96]
        stp     d4, d5, [sp, #112]
        stp     d6, d7, [sp, #128]
        mov     x28, sp
        sub     sp, sp, #4096
        mov     x8, x9
        adr     x16, 1f
        str     x16, [x28, #-8]!
        br      x11
1:      mov     sp, x28
        ldp     x0, x1, [sp]
        ldp     d0, d1, [sp, #80]
        ldp     d2, d3, [sp, #96]
        add     sp, sp, #144
        restore
        ret
from_foreign_end:

// libc called one of the runtime's routines, at x9, with one argument.
from_libc:
        save
        mov     x4, x0
        mov     x28, sp
        sub     sp, sp, #4096
        adr     x16, 1f
        str     x16, [x28, #-8]!
        br      x9
1:      mov     sp, x28
        restore
        ret
from_libc_end:
