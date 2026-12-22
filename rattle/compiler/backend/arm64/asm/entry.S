// Copyright 2026 Qubitpage
// SPDX-License-Identifier: Apache-2.0
//
// The system calls of the runtime and of std, on ARM64 Linux and Android. Translated code calls this as x86-64 code calls
// `_windows_system_call` on Windows: x86-64 Linux's number in rax (x0), the arguments in rdi, rsi, rdx, r10, r8, r9
// (x4, x3, x2, x7, x5, x6), and the return address pushed at x28. The result goes in x0. All else that has a value is kept.
        .text
        .globl  entry
entry:
        cmp     x0, #56
        b.eq    clone
        sub     x16, x28, #128
        and     x16, x16, #~15
        mov     x17, sp                 // C code in the process counts on it (see ../../abi/ffi/asm/arm64.S)
        mov     sp, x16
        stp     x1, x2, [sp]
        stp     x3, x4, [sp, #16]
        stp     x5, x6, [sp, #32]
        stp     x7, x8, [sp, #48]
        stp     x4, x3, [sp, #64]
        stp     x2, x7, [sp, #80]
        stp     x5, x6, [sp, #96]
        str     x17, [sp, #112]
        add     x1, sp, #64
        bl      emulate
        ldp     x1, x2, [sp]
        ldp     x3, x4, [sp, #16]
        ldp     x5, x6, [sp, #32]
        ldp     x7, x8, [sp, #48]
        ldr     x17, [sp, #112]
        mov     sp, x17
        ldr     x16, [x28], #8
        ret     x16

// clone(flags, stack): the child goes on after the call too, with 0 and its own stack. Its caller then adds 128 to the
// stack pointer, as it does in the parent.
clone:
        mov     x9, x1
        mov     x10, x2
        mov     x11, x3
        mov     x12, x4
        mov     x13, x5
        mov     x14, x8
        mov     x15, x7
        ldr     x17, [x28], #8
        mov     x0, x12
        mov     x1, x11
        mov     x2, #0
        mov     x3, #0
        mov     x4, #0
        mov     x8, #220
        svc     #0
        mov     x1, x9
        mov     x2, x10
        mov     x3, x11
        mov     x4, x12
        mov     x5, x13
        mov     x7, x15
        mov     x8, x14
        cbnz    x0, 1f
        sub     x28, x11, #128
1:      br      x17
