# Rattle Windows runtime: emulates the Linux system calls that Rattle's runtime and std make.
#
# Entry (from `linux::call` in runtime_windows):  rax = Linux call number, arguments in rdi, rsi,
# rdx, r10, r8, r9, rcx = address of the runtime's cell (emu.c's state, then the TLS index),
# followed by the import address table (set by the Rattle prefix), [rsp] =
# return address on the Rattle stack. Exit: result in rax (negative errno on failure); rcx and r11 may
# change, everything else (including xmm0-5 and the flags' meaning for later compares) is kept.
#
# Every call runs on the thread's Windows stack, whose top W is kept in the thread's TLS slot
# (TEB TlsSlots, gs:[0x1480 + 8 * index]; the index is below 64). W points to a 64-byte block owned
# by the thread:
#   [W+0]  address of a region to free when the thread exits (its own Rattle stack)
#   [W+8]  its length
#   [W+16] the main thread's stack limit for getrlimit(RLIMIT_STACK)

        .intel_syntax noprefix
        .include "offsets.inc"

        .set F_RSP,   0x60
        .set F_RDI,   0x68
        .set F_RSI,   0x70
        .set F_RDX,   0x78
        .set F_R8,    0x80
        .set F_R9,    0x88
        .set F_R10,   0x90
        .set F_RBX,   0x98
        .set F_RBP,   0xa0
        .set F_R12,   0xa8
        .set F_R13,   0xb0
        .set F_R14,   0xb8
        .set F_R15,   0xc0
        .set F_XMM,   0xd0          # six 16-byte slots, to 0x130
        .set F_TMP,   0x130         # 0x80 bytes of scratch, to 0x1b0
        .set F_SIZE,  0x1c0

        .set ENOSYS, 38
        .set ENOMEM, 12
        .set EAGAIN, 11
        .set EINVAL, 22
        .set EBADF, 9
        .set ETIMEDOUT, 110
        .set EIO, 5

        .text
        .globl dispatch
dispatch:
        mov     r11, rsp
        mov     rsp, rcx                    # the cell, for a moment
        mov     rcx, [rcx+8]                # the TLS index
        mov     rcx, gs:[rcx*8+0x1480]      # W
        xchg    rsp, rcx
        sub     rsp, F_SIZE
        mov     [rsp+F_RSP], r11
        mov     [rsp+F_RDI], rdi
        mov     [rsp+F_RSI], rsi
        mov     [rsp+F_RDX], rdx
        mov     [rsp+F_R8], r8
        mov     [rsp+F_R9], r9
        mov     [rsp+F_R10], r10
        mov     [rsp+F_RBX], rbx
        mov     [rsp+F_RBP], rbp
        mov     [rsp+F_R12], r12
        mov     [rsp+F_R13], r13
        mov     [rsp+F_R14], r14
        mov     [rsp+F_R15], r15
        movdqu  [rsp+F_XMM+0x00], xmm0
        movdqu  [rsp+F_XMM+0x10], xmm1
        movdqu  [rsp+F_XMM+0x20], xmm2
        movdqu  [rsp+F_XMM+0x30], xmm3
        movdqu  [rsp+F_XMM+0x40], xmm4
        movdqu  [rsp+F_XMM+0x50], xmm5
        lea     r15, [rcx+16]               # the import table

        cmp     eax, 9
        je      sys_mmap
        cmp     eax, 11
        je      sys_munmap
        cmp     eax, 13
        je      ret_zero                    # rt_sigaction: Windows has no SIGPIPE
        cmp     eax, 14
        je      sys_sigprocmask
        cmp     eax, 24
        je      sys_yield
        cmp     eax, 25
        je      ret_enomem                  # mremap: refused; the heap copies instead
        cmp     eax, 28
        je      sys_madvise
        cmp     eax, 35
        je      sys_nanosleep
        cmp     eax, 56
        je      sys_clone
        cmp     eax, 60
        je      sys_exit
        cmp     eax, 97
        je      sys_getrlimit
        cmp     eax, 99
        je      sys_sysinfo
        cmp     eax, 202
        je      sys_futex
        cmp     eax, 228
        je      sys_clock_gettime
        cmp     eax, 231
        je      sys_exit_group
        cmp     eax, 318
        je      sys_getrandom
        # Everything else, files above all, is in emu.c.
        mov     [rsp+F_TMP+0x00], rdi
        mov     [rsp+F_TMP+0x08], rsi
        mov     [rsp+F_TMP+0x10], rdx
        mov     [rsp+F_TMP+0x18], r10
        mov     [rsp+F_TMP+0x20], r8
        mov     [rsp+F_TMP+0x28], r9
        mov     rcx, rax
        lea     rdx, [rsp+F_TMP]
        mov     r8, r15
        lea     r9, [r15-16]
        call    emulate
        jmp     done

ret_zero:
        xor     eax, eax
        jmp     done
ret_enomem:
        mov     rax, -ENOMEM
        jmp     done

done:
        mov     rdi, [rsp+F_RDI]
        mov     rsi, [rsp+F_RSI]
        mov     rdx, [rsp+F_RDX]
        mov     r8, [rsp+F_R8]
        mov     r9, [rsp+F_R9]
        mov     r10, [rsp+F_R10]
        mov     rbx, [rsp+F_RBX]
        mov     rbp, [rsp+F_RBP]
        mov     r12, [rsp+F_R12]
        mov     r13, [rsp+F_R13]
        mov     r14, [rsp+F_R14]
        mov     r15, [rsp+F_R15]
        movdqu  xmm0, [rsp+F_XMM+0x00]
        movdqu  xmm1, [rsp+F_XMM+0x10]
        movdqu  xmm2, [rsp+F_XMM+0x20]
        movdqu  xmm3, [rsp+F_XMM+0x30]
        movdqu  xmm4, [rsp+F_XMM+0x40]
        movdqu  xmm5, [rsp+F_XMM+0x50]
        mov     rsp, [rsp+F_RSP]
        ret

# ---------------------------------------------------------------- memory

sys_mmap:                                   # mmap(0, len, RW, PRIVATE|ANONYMOUS, -1, 0)
        xor     ecx, ecx
        mov     rdx, rsi
        mov     r8d, 0x3000                 # MEM_COMMIT | MEM_RESERVE
        mov     r9d, 4                      # PAGE_READWRITE
        call    [r15+IAT_VirtualAlloc]
        test    rax, rax
        jz      ret_enomem
        jmp     done

sys_munmap:                                 # munmap(addr, len)
        mov     rcx, [rsp+F_RSP]            # the caller's own stack can't go yet
        cmp     rcx, rdi
        jb      1f
        lea     rdx, [rdi+rsi]
        cmp     rcx, rdx
        jae     1f
        lea     rax, [rsp+F_SIZE]           # W
        mov     [rax], rdi
        mov     [rax+8], rsi
        jmp     ret_zero
1:      # A whole allocation is given back with its addresses; Windows can't do that for a part of one.
        mov     r12, rdi
        lea     r13, [rdi+rsi]
        mov     rcx, r12
        call    allocation_of
        cmp     rax, r12
        jne     2f
        lea     rcx, [r13-1]
        call    allocation_of
        cmp     rax, r12
        jne     2f
        lea     rcx, [r13+4095]
        and     rcx, -4096
        call    allocation_of
        cmp     rax, r12
        je      2f
        mov     rcx, r12
        xor     edx, edx
        mov     r8d, 0x8000                 # MEM_RELEASE
        call    [r15+IAT_VirtualFree]
        test    eax, eax
        jnz     ret_zero
2:      mov     rdi, [rsp+F_RDI]
        mov     rsi, [rsp+F_RSI]
        xor     ebx, ebx                    # no recommit
        call    decommit
        jmp     ret_zero

# The start of the allocation that the address in rcx is in, or 0.
allocation_of:
        sub     rsp, 40
        lea     rdx, [rsp+48+F_TMP]
        mov     r8d, 48
        call    [r15+IAT_VirtualQuery]
        test    rax, rax
        jz      1f
        xor     eax, eax
        cmp     dword ptr [rsp+48+F_TMP+32], 0x10000     # MEM_FREE
        cmovne  rax, [rsp+48+F_TMP+8]       # AllocationBase
1:      add     rsp, 40
        ret

sys_madvise:                                # madvise(addr, len, advice)
        cmp     edx, 4                      # MADV_DONTNEED: drop the pages, which read as zero again
        jne     ret_zero
        mov     ebx, 1
        call    decommit
        jmp     ret_zero

# Helpers called from the frame keep 40 bytes of their own, so that a Windows function's shadow
# space never covers their return address.
# Decommits [rdi, rdi+rsi) region by region; with ebx = 1 it commits each piece again, so that it
# reads as zeros. Uses r12-r14.
decommit:
        sub     rsp, 40                     # its own shadow space; keeps the alignment
        mov     r12, rdi
        lea     r13, [rdi+rsi]
2:      cmp     r12, r13
        jae     4f
        mov     rcx, r12
        lea     rdx, [rsp+48+F_TMP]
        mov     r8d, 48
        call    [r15+IAT_VirtualQuery]
        test    rax, rax
        jz      4f
        mov     r14, [rsp+48+F_TMP+0]        # BaseAddress
        add     r14, [rsp+48+F_TMP+24]       # + RegionSize
        cmp     r14, r13
        cmova   r14, r13
        cmp     dword ptr [rsp+48+F_TMP+32], 0x1000   # MEM_COMMIT
        jne     3f
        mov     rcx, r12
        mov     rdx, r14
        sub     rdx, r12
        mov     r8d, 0x4000                 # MEM_DECOMMIT
        call    [r15+IAT_VirtualFree]
        test    ebx, ebx
        jz      3f
        mov     rcx, r12
        mov     rdx, r14
        sub     rdx, r12
        mov     r8d, 0x1000                 # MEM_COMMIT
        mov     r9d, 4
        call    [r15+IAT_VirtualAlloc]
3:      mov     r12, r14
        jmp     2b
4:      add     rsp, 40
        ret

# ---------------------------------------------------------------- threads

sys_yield:
        call    [r15+IAT_SwitchToThread]
        jmp     ret_zero

sys_futex:                                  # futex(word, op, value, timeout)
        and     esi, 0x7f
        cmp     esi, 0
        je      5f
        cmp     esi, 1
        jne     6f
        mov     rcx, rdi                    # FUTEX_WAKE
        cmp     edx, 1
        je      7f
        call    [r15+IAT_WakeByAddressAll]
        jmp     ret_zero
7:      call    [r15+IAT_WakeByAddressSingle]
        jmp     ret_zero
5:      mov     [rsp+F_TMP], edx            # FUTEX_WAIT: the value to compare
        mov     r9d, 0xffffffff             # INFINITE
        test    r10, r10
        jz      8f
        cmp     dword ptr [r10+4], 0        # a wait of more than 136 years would overflow: without an end
        jne     8f
        imul    rax, [r10], 1000            # milliseconds, rounded up
        mov     rcx, [r10+8]
        add     rcx, 999999
        mov     r8, rax
        mov     rax, rcx
        xor     edx, edx
        mov     ecx, 1000000
        div     rcx
        add     rax, r8
        mov     r9d, 0xfffffffe
        cmp     rax, r9
        cmovb   r9, rax
8:      mov     rcx, [rsp+F_RDI]
        lea     rdx, [rsp+F_TMP]
        mov     r8d, 4
        call    [r15+IAT_WaitOnAddress]
        test    eax, eax
        jnz     ret_zero
        mov     rax, -ETIMEDOUT
        jmp     done
6:      mov     rax, -ENOSYS
        jmp     done

sys_clone:                                  # clone(flags, stack): the child goes on after the call
        mov     rbx, rsi
        sub     rbx, 128+0x80               # the context, below the child's red zone
        and     rbx, -16
        mov     rcx, [rsp+F_RSP]
        mov     rax, [rcx]
        mov     [rbx+0x00], rax             # where the child goes on
        mov     [rbx+0x08], rsi             # its stack
        mov     rax, [rsp+F_RBX]
        mov     [rbx+0x10], rax
        mov     rax, [rsp+F_RBP]
        mov     [rbx+0x18], rax
        mov     rax, [rsp+F_RDI]
        mov     [rbx+0x20], rax
        mov     rax, [rsp+F_RSI]
        mov     [rbx+0x28], rax
        mov     rax, [rsp+F_RDX]
        mov     [rbx+0x30], rax
        mov     rax, [rsp+F_R8]
        mov     [rbx+0x38], rax
        mov     rax, [rsp+F_R9]
        mov     [rbx+0x40], rax
        mov     rax, [rsp+F_R10]
        mov     [rbx+0x48], rax
        mov     rax, [rsp+F_R12]
        mov     [rbx+0x50], rax
        mov     rax, [rsp+F_R13]
        mov     [rbx+0x58], rax
        mov     rax, [rsp+F_R14]
        mov     [rbx+0x60], rax
        mov     rax, [rsp+F_R15]
        mov     [rbx+0x68], rax
        mov     [rbx+0x70], r15             # the import table, for the child's first steps
        xor     ecx, ecx
        mov     edx, 0x40000                # a 256 KiB Windows stack for system calls
        lea     r8, [rip+child]
        mov     r9, rbx
        mov     qword ptr [rsp+0x20], 0
        mov     qword ptr [rsp+0x28], 0
        call    [r15+IAT_CreateThread]
        test    rax, rax
        jz      9f
        mov     rcx, rax
        call    [r15+IAT_CloseHandle]
        mov     eax, 1                      # a thread id; the parent only checks its sign
        jmp     done
9:      mov     rax, -EAGAIN
        jmp     done

# A new Windows thread: rcx = the context. It sets up its block, then becomes the Linux child.
child:
        and     rsp, -16
        sub     rsp, 0x40
        xor     eax, eax
        mov     [rsp], rax
        mov     [rsp+8], rax
        mov     [rsp+16], rax
        mov     rax, [rcx+0x70]             # the import table; the TLS index is the word before it
        mov     rax, [rax-8]
        mov     gs:[rax*8+0x1480], rsp
        mov     rbx, [rcx+0x10]
        mov     rbp, [rcx+0x18]
        mov     rdi, [rcx+0x20]
        mov     rsi, [rcx+0x28]
        mov     rdx, [rcx+0x30]
        mov     r8,  [rcx+0x38]
        mov     r9,  [rcx+0x40]
        mov     r10, [rcx+0x48]
        mov     r12, [rcx+0x50]
        mov     r13, [rcx+0x58]
        mov     r14, [rcx+0x60]
        mov     r15, [rcx+0x68]
        mov     r11, [rcx+0x00]
        mov     rsp, [rcx+0x08]
        sub     rsp, 128                    # the caller adds it back after the call
        xor     eax, eax
        cmp     rax, 0                      # as `cmp rax, 0` after the call would leave them
        jmp     r11

sys_exit:                                   # exit(code): this thread only
        lea     rax, [rsp+F_SIZE]           # W
        mov     rcx, [rax]
        test    rcx, rcx
        jz      1f
        xor     edx, edx
        mov     r8d, 0x8000                 # MEM_RELEASE, which needs the region's start
        call    [r15+IAT_VirtualFree]
        test    eax, eax
        jnz     1f
        lea     rax, [rsp+F_SIZE]
        mov     rdi, [rax]
        mov     rsi, [rax+8]
        xor     ebx, ebx
        call    decommit
1:      mov     ecx, [rsp+F_RDI]
        call    [r15+IAT_ExitThread]
        ud2

sys_exit_group:
        # Not ExitProcess: a thread that is ending at that moment can put its own status in place
        # of this one. This also ends every thread at once, as Linux does.
        mov     edx, edi
        mov     rcx, -1
        call    [r15+IAT_TerminateProcess]
        ud2

# ---------------------------------------------------------------- the start's questions

sys_getrlimit:                              # getrlimit(resource, limit)
        mov     rax, -1                     # RLIM_INFINITY
        cmp     edi, 3                      # RLIMIT_STACK
        jne     1f
        lea     rax, [rsp+F_SIZE]
        mov     rax, [rax+16]
1:      mov     [rsi], rax
        mov     [rsi+8], rax
        jmp     ret_zero

sys_sysinfo:                                # sysinfo(info): only the memory counts
        mov     rbx, rdi
        xor     eax, eax
        mov     ecx, 14
1:      mov     [rbx+rcx*8-8], rax
        loop    1b
        mov     dword ptr [rsp+F_TMP], 64
        lea     rcx, [rsp+F_TMP]
        call    [r15+IAT_GlobalMemoryStatusEx]
        mov     rax, [rsp+F_TMP+8]          # ullTotalPhys
        mov     [rbx+32], rax
        mov     rax, [rsp+F_TMP+16]         # ullAvailPhys
        mov     [rbx+40], rax
        mov     rax, [rsp+F_TMP+24]         # ullTotalPageFile, which counts the memory too
        sub     rax, [rsp+F_TMP+8]
        jae     2f
        xor     eax, eax
2:      mov     [rbx+64], rax
        mov     dword ptr [rbx+104], 1      # mem_unit
        jmp     ret_zero

sys_sigprocmask:                            # the start asks with an invalid operation
        cmp     edi, 3
        jne     ret_zero
        mov     rax, -EINVAL
        jmp     done

# ---------------------------------------------------------------- time

sys_clock_gettime:                          # clock_gettime(clock, time)
        mov     rbx, rsi
        test    edi, edi                    # CLOCK_REALTIME
        jnz     1f
        lea     rcx, [rsp+F_TMP]
        call    [r15+IAT_GetSystemTimePreciseAsFileTime]
        mov     rax, [rsp+F_TMP]
        movabs  rcx, 116444736000000000     # 1601 to 1970, in 100 ns
        sub     rax, rcx
        xor     edx, edx
        mov     ecx, 10000000
        div     rcx
        mov     [rbx], rax
        imul    rdx, rdx, 100
        mov     [rbx+8], rdx
        jmp     ret_zero
1:      lea     rcx, [rsp+F_TMP]
        call    [r15+IAT_QueryPerformanceCounter]
        lea     rcx, [rsp+F_TMP+8]
        call    [r15+IAT_QueryPerformanceFrequency]
        mov     rax, [rsp+F_TMP]
        mov     rcx, [rsp+F_TMP+8]
        xor     edx, edx
        div     rcx
        mov     [rbx], rax
        mov     rax, rdx
        mov     r8d, 1000000000
        mul     r8
        div     rcx
        mov     [rbx+8], rax
        jmp     ret_zero

sys_nanosleep:                              # nanosleep(request, remaining)
        mov     rax, [rdi]
        mov     ecx, 0xfffffffe
        cmp     rax, rcx                    # so that the milliseconds can't overflow
        cmova   rax, rcx
        imul    rax, rax, 1000
        mov     rcx, [rdi+8]
        add     rcx, 999999
        mov     r8, rax
        mov     rax, rcx
        xor     edx, edx
        mov     ecx, 1000000
        div     rcx
        add     rax, r8
        mov     ecx, 0xfffffffe
        cmp     rax, rcx
        cmova   rax, rcx
        mov     ecx, eax
        call    [r15+IAT_Sleep]
        jmp     ret_zero

sys_getrandom:                              # getrandom(buffer, length, flags)
        mov     rcx, rdi
        mov     rdx, rsi
        call    [r15+IAT_ProcessPrng]
        mov     rax, [rsp+F_RSI]
        jmp     done


# ---------------------------------------------------------------- the window procedure
# Windows calls a window procedure in a thunk that emu.c makes, which puts the state in r11. This
# passes it on as the fifth argument of emu.c's window_procedure. rsp = 8 mod 16 at the entry.
        .globl  window_procedure_entry
window_procedure_entry:
        sub     rsp, 56
        mov     [rsp+32], r11
        call    window_procedure
        add     rsp, 56
        ret
