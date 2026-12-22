// Copyright 2026 Qubitpage
// SPDX-License-Identifier: Apache-2.0
//
// The runtime on macOS and iOS, on ARM64. Translated code has its stack at x28 and never uses sp, so sp stays on the stack
// that macOS gave the thread, and the system's functions run there.
//
// Each of these starts with x17 at the end of the thread locals. The linker puts the runtime's cell and the table of the
// system's functions at the next multiple of 16 KiB.
        .macro  table to
        add     \to, x17, #3, lsl #12
        add     \to, \to, #0xfff
        and     \to, \to, #~0x3fff
        .endm

// A system call, made as x86-64 code calls `_windows_system_call`: Linux's number in rax (x0), the arguments in rdi, rsi,
// rdx, r10, r8, r9 (x4, x3, x2, x7, x5, x6), and the return address pushed at x28. The result goes in x0. All else that has a
// value is kept.
        .section .text.entry, "ax"
        .globl  entry
entry:
        sub     sp, sp, #384
        stp     x1, x2, [sp]
        stp     x3, x4, [sp, #16]
        stp     x5, x6, [sp, #32]
        stp     x7, x8, [sp, #48]
        stp     x4, x3, [sp, #64]
        stp     x2, x7, [sp, #80]
        stp     x5, x6, [sp, #96]
        stp     q0, q1, [sp, #112]
        stp     q2, q3, [sp, #144]
        stp     q4, q5, [sp, #176]
        stp     q6, q7, [sp, #208]
        stp     q8, q9, [sp, #240]
        stp     q10, q11, [sp, #272]
        stp     q12, q13, [sp, #304]
        stp     q14, q15, [sp, #336]
        str     x30, [sp, #368]
        add     x1, sp, #64
        table   x2
        cmp     x0, #56
        b.eq    clone
        cmp     x0, #0x1000
        b.eq    end
        bl      emulate
given:
        ldr     x30, [sp, #368]
        ldp     q0, q1, [sp, #112]
        ldp     q2, q3, [sp, #144]
        ldp     q4, q5, [sp, #176]
        ldp     q6, q7, [sp, #208]
        ldp     q8, q9, [sp, #240]
        ldp     q10, q11, [sp, #272]
        ldp     q12, q13, [sp, #304]
        ldp     q14, q15, [sp, #336]
        ldp     x1, x2, [sp]
        ldp     x3, x4, [sp, #16]
        ldp     x5, x6, [sp, #32]
        ldp     x7, x8, [sp, #48]
        add     sp, sp, #384
        ldr     x16, [x28], #8
        ret     x16

// clone(flags, stack): the child goes on after the call too, with 0 and its own stack. What it starts with waits on that.
clone:
        sub     x9, x3, #256
        and     x9, x9, #~15
        ldr     x10, [x28]
        sub     x11, x3, #128           // the caller adds that back
        stp     x10, x11, [x9]
        ldp     x10, x11, [sp]
        stp     x10, x11, [x9, #16]
        ldp     x10, x11, [sp, #16]
        stp     x10, x11, [x9, #32]
        ldp     x10, x11, [sp, #32]
        stp     x10, x11, [x9, #48]
        ldp     x10, x11, [sp, #48]
        stp     x10, x11, [x9, #64]
        stp     x19, x20, [x9, #80]
        stp     x21, x22, [x9, #96]
        stp     x23, x29, [x9, #112]
        mov     x0, x2
        adr     x1, child
        mov     x2, x9
        bl      new_thread
        b       given

child:
        mov     x9, x0
        ldp     x16, x28, [x9]
        ldp     x1, x2, [x9, #16]
        ldp     x3, x4, [x9, #32]
        ldp     x5, x6, [x9, #48]
        ldp     x7, x8, [x9, #64]
        ldp     x19, x20, [x9, #80]
        ldp     x21, x22, [x9, #96]
        ldp     x23, x29, [x9, #112]
        mov     x0, #0
        br      x16

// Unmaps the x3 bytes at x4, unless x3 is 0, and ends the thread. Its Rattle stack may be among them.
end:
        mov     x0, x2
        mov     x1, x4
        mov     x2, x3
        b       end_thread

// `main`, which dyld calls with the arguments, the environment and x17 as above. It goes on to the code that follows.
        .section .text.first, "ax"
        .globl  first
first:
        table   x3
        bl      make_stack
        mov     x28, x0
        b       follows

// `int rattle_main(int argc, char **argv)` of a library: a thread runs the program, and this returns once that ends.
        .section .text.library, "ax"
        .globl  library
library:
        table   x2
        adr     x3, library_thread
        adr     x4, follows
        b       run_library
library_thread:                         // x0 is what `run_library` gave: the code that follows, and the program's stack
        ldp     x9, x28, [x0]
        br      x9
