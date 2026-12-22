# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Calls between Rattle code and C on x86-64 Windows. C runs on the thread's Windows stack, whose top W is in a TLS slot (see
# ../../../runtime_windows/asm/dispatch.S). While a function of C's runs, W has what a callback needs:
#   [W+0x20]  Rattle's stack pointer, [W+0x28] its thread locals (r14), [W+0x30] its stack's limit (r15)
#
# build.sh writes each routine between its two labels into ../targets/src/windows_code.rt.
        .intel_syntax noprefix
        .text

# rcx = the runtime's cell, r12 = the function, r13 = its slots, rbx = how many they are, an even number of at least 4.
call_foreign:
        mov     rcx, [rcx+8]
        mov     rsi, gs:[rcx*8+0x1480]
        push    qword ptr [rsi+0x20]
        push    qword ptr [rsi+0x28]
        push    qword ptr [rsi+0x30]
        mov     [rsi+0x20], rsp
        mov     [rsi+0x28], r14
        mov     [rsi+0x30], r15
        mov     rdi, rsp
        lea     rax, [rbx*8]
        mov     rsp, rsi
        sub     rsp, rax
        mov     rcx, rbx
1:      mov     rax, [r13+rcx*8-8]
        mov     [rsp+rcx*8-8], rax
        dec     rcx
        jnz     1b
        mov     rcx, [rsp]
        mov     rdx, [rsp+8]
        mov     r8, [rsp+16]
        mov     r9, [rsp+24]
        movq    xmm0, rcx
        movq    xmm1, rdx
        movq    xmm2, r8
        movq    xmm3, r9
        call    r12
        mov     [r13], rax
        movups  [r13+8], xmm0               # all of it, for a number of 128 bits
        cld
        mov     rsp, rdi
        pop     qword ptr [rsi+0x30]
        pop     qword ptr [rsi+0x28]
        pop     qword ptr [rsi+0x20]
        ret
call_foreign_end:

# C called a function of ours: rax = its body, r11 = the runtime's cell.
from_foreign:
        push    rbx
        push    rbp
        push    rdi
        push    rsi
        push    r12
        push    r13
        push    r14
        push    r15
        lea     rbx, [rsp+72]
        sub     rsp, 0xa8
        movups  [rsp], xmm6
        movups  [rsp+0x10], xmm7
        movups  [rsp+0x20], xmm8
        movups  [rsp+0x30], xmm9
        movups  [rsp+0x40], xmm10
        movups  [rsp+0x50], xmm11
        movups  [rsp+0x60], xmm12
        movups  [rsp+0x70], xmm13
        movups  [rsp+0x80], xmm14
        movups  [rsp+0x90], xmm15
        sub     rsp, 0x50                   # the frame of ../targets/src/other.rt
        mov     [rsp], rcx
        mov     [rsp+8], rdx
        mov     [rsp+16], r8
        mov     [rsp+24], r9
        movq    [rsp+32], xmm0
        movq    [rsp+40], xmm1
        movq    [rsp+48], xmm2
        movq    [rsp+56], xmm3
        mov     [rsp+72], rbx
        mov     rbp, [r11+8]
        mov     r12, gs:[rbp*8+0x1480]
        test    r12, r12                    # a thread that C started has no Rattle stack
        jz      3f
        cmp     qword ptr [r12+0x20], 0
        je      3f
        mov     r13, rsp
        # What our code asks of Windows runs below C's frames.
        sub     rsp, 0x40
        mov     rcx, [r12]
        mov     [rsp], rcx
        mov     rcx, [r12+8]
        mov     [rsp+8], rcx
        mov     rcx, [r12+16]
        mov     [rsp+16], rcx
        xor     ecx, ecx
        mov     [rsp+0x20], rcx
        mov     gs:[rbp*8+0x1480], rsp
        mov     r14, [r12+0x28]
        mov     r15, [r12+0x30]
        mov     rsp, [r12+0x20]
        mov     r10, r13
        call    rax
        mov     gs:[rbp*8+0x1480], r12
        mov     rsp, r13
        mov     rax, [rsp]
        movups  xmm0, [rsp+8]
        add     rsp, 0x50
        movups  xmm6, [rsp]
        movups  xmm7, [rsp+0x10]
        movups  xmm8, [rsp+0x20]
        movups  xmm9, [rsp+0x30]
        movups  xmm10, [rsp+0x40]
        movups  xmm11, [rsp+0x50]
        movups  xmm12, [rsp+0x60]
        movups  xmm13, [rsp+0x70]
        movups  xmm14, [rsp+0x80]
        movups  xmm15, [rsp+0x90]
        add     rsp, 0xa8
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rsi
        pop     rdi
        pop     rbp
        pop     rbx
        ret
3:      mov     ecx, 0xc0000420             # an assertion that failed; int 0x29 would report it as corruption
        ud2
from_foreign_end:
