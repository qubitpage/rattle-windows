        .intel_syntax noprefix
        .text
# long long linux_call(void *blob, void *iat, long long nr, long long a1, a2, a3, a4, a5, a6)
# MS ABI: rcx=blob rdx=iat r8=nr r9=a1, stack: a2..a6 at [rsp+40..]
        .globl linux_call
linux_call:
        push    rdi
        push    rsi
        push    rbx
        push    r12
        mov     r11, rcx                    # blob
        mov     rax, r8                     # nr
        mov     rdi, r9                     # a1
        mov     rsi, [rsp+32+40]            # a2
        mov     r12, rdx                    # iat
        mov     rdx, [rsp+32+48]            # a3
        mov     r10, [rsp+32+56]            # a4
        mov     r8,  [rsp+32+64]            # a5
        mov     r9,  [rsp+32+72]            # a6
        mov     rcx, r12
        lea     rsp, [rsp-128]
        call    r11
        lea     rsp, [rsp+128]
        pop     r12
        pop     rbx
        pop     rsi
        pop     rdi
        ret

# long long clone_call(void *blob, void *iat, void *child_stack, void (*child_main)(void))
# The child resumes after the call with rax = 0 on child_stack - 128.
        .globl clone_call
clone_call:
        push    rdi
        push    rsi
        push    rbx
        push    r12
        push    r13
        push    r14
        push    r15
        push    rbp
        mov     r11, rcx
        mov     rax, 56
        mov     edi, 0x50f00
        mov     rsi, r8                     # the child's stack
        mov     rbx, r9                     # child_main, kept in rbx for the child
        mov     rcx, rdx
        lea     rsp, [rsp-128]
        call    r11
        lea     rsp, [rsp+128]
        cmp     rax, 0
        je      child
        pop     rbp
        pop     r15
        pop     r14
        pop     r13
        pop     r12
        pop     rbx
        pop     rsi
        pop     rdi
        ret
child:
        and     rsp, -16
        sub     rsp, 32
        call    rbx
        ud2
