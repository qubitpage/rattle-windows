# Rattle Windows runtime: the process's first instructions. Windows calls the entry point with
# rsp = 8 mod 16. The Rattle prefix has put in rcx the address of the runtime's cell (16 bytes:
# emu.c's state and the TLS index), which the import address table follows.
#
# It keeps the Windows stack for system calls (its top in a TLS slot, see dispatch.S), allocates the
# Rattle main stack, and lays out at its top what Linux gives a new process: argc, the arguments,
# a null, the environment, a null, an empty auxiliary vector, and the strings, followed by a copy of
# the program's path. Then it falls through to the Linux start code, which follows this blob.

        .intel_syntax noprefix
        .include "offsets.inc"

        .set STACK_BYTES, 0x4000000         # 64 MiB, all committed, so that nothing probes it
        .set STRINGS_BYTES, 0x100000        # the top 1 MiB holds the strings
        .set ABOVE_PATH, 9216 + 8192        # what Linux's start assumes, and some
        .set CP_UTF8, 65001

        # The frame, from rsp after the setup.
        .set F_ARGC, 0x40
        .set F_ENV, 0x48
        .set F_ENVC, 0x50
        .set F_LIMIT, 0x58

        .text
        .globl prestart
prestart:
        lea     r15, [rcx+16]
        and     rsp, -16
        sub     rsp, 0x40
        xor     eax, eax
        mov     [rsp], rax
        mov     [rsp+8], rax
        mov     [rsp+16], rax
        mov     [rsp+24], rax
        mov     rbx, rsp                    # the thread's block
        sub     rsp, 0x80
        call    [r15+IAT_TlsAlloc]
        cmp     eax, 64                     # only the TEB's own 64 slots are read directly
        jae     failed
        mov     [r15-8], rax
        mov     gs:[rax*8+0x1480], rbx

        # The compiler makes code for x86-64-v3. An older processor would stop at some instruction with
        # nothing said, so it is told here.
        mov     rbp, rbx
        xor     eax, eax
        cpuid
        cmp     eax, 7
        jb      old_processor
        mov     eax, 1
        cpuid
        and     ecx, 0x38c01000             # FMA, MOVBE, POPCNT, OSXSAVE, AVX, F16C
        cmp     ecx, 0x38c01000
        jne     old_processor
        xor     ecx, ecx
        xgetbv
        and     eax, 6                      # Windows keeps the wide registers
        cmp     eax, 6
        jne     old_processor
        mov     eax, 7
        xor     ecx, ecx
        cpuid
        and     ebx, 0x128                  # BMI1, AVX2, BMI2
        cmp     ebx, 0x128
        jne     old_processor
        mov     eax, 0x80000001
        cpuid
        test    ecx, 0x20                   # LZCNT
        jz      old_processor
        mov     rbx, rbp

        mov     ecx, 0x8003                 # no error dialogs: a crash just ends the process
        call    [r15+IAT_SetErrorMode]

        xor     ecx, ecx
        mov     edx, STACK_BYTES
        mov     r8d, 0x3000                 # MEM_COMMIT | MEM_RESERVE
        mov     r9d, 4                      # PAGE_READWRITE
        call    [r15+IAT_VirtualAlloc]
        test    rax, rax
        jz      failed
        mov     r12, rax                    # the stack's lowest address
        lea     r13, [rax+STACK_BYTES-STRINGS_BYTES]    # where the next string goes
        lea     rax, [r12+STACK_BYTES-ABOVE_PATH]
        mov     [rsp+F_LIMIT], rax          # the strings end before this

        call    [r15+IAT_GetCommandLineW]
        mov     rcx, rax
        lea     rdx, [rsp+F_ARGC]
        mov     dword ptr [rdx], 0
        call    [r15+IAT_CommandLineToArgvW]
        mov     r14, rax                    # the arguments, as UTF-16
        test    rax, rax
        jnz     1f
        mov     dword ptr [rsp+F_ARGC], 0
1:
        call    [r15+IAT_GetEnvironmentStringsW]
        mov     [rsp+F_ENV], rax
        xor     ecx, ecx                    # count the variables
        test    rax, rax
        jz      3f
2:      cmp     word ptr [rax], 0
        je      3f
        inc     rcx
4:      add     rax, 2
        cmp     word ptr [rax-2], 0
        jne     4b
        jmp     2b
3:      mov     [rsp+F_ENVC], rcx

        # The pointers go just below the strings: argc, the arguments and a null, the variables and
        # a null, and two nulls for the auxiliary vector.
        movsxd  rax, dword ptr [rsp+F_ARGC]
        add     rax, rcx
        add     rax, 5
        shl     rax, 3
        mov     rbp, r13
        sub     rbp, rax
        and     rbp, -16                    # the Linux stack pointer
        mov     rdi, rbp                    # where the next pointer goes
        movsxd  rax, dword ptr [rsp+F_ARGC]
        mov     [rdi], rax
        add     rdi, 8

        xor     esi, esi                    # the arguments
5:      movsxd  rax, dword ptr [rsp+F_ARGC]
        cmp     rsi, rax
        jae     6f
        mov     rcx, [r14+rsi*8]
        call    convert
        inc     rsi
        jmp     5b
6:      mov     qword ptr [rdi], 0
        add     rdi, 8

        mov     rcx, [rsp+F_ENV]            # the variables
        mov     rsi, [rsp+F_ENVC]
7:      test    rsi, rsi
        jz      9f
        mov     [rsp+0x60], rcx
        call    convert
        mov     rcx, [rsp+0x60]
8:      add     rcx, 2
        cmp     word ptr [rcx-2], 0
        jne     8b
        dec     rsi
        jmp     7b
9:      xor     eax, eax
        mov     [rdi], rax
        mov     [rdi+8], rax                # AT_NULL
        mov     [rdi+16], rax

        # A copy of the program's path follows the last string, as Linux puts it there.
        test    r14, r14
        jz      10f
        cmp     dword ptr [rsp+F_ARGC], 0
        je      10f
        mov     rcx, [r14]
        lea     rdi, [rsp+0x70]             # a scratch slot takes the unwanted pointer
        call    convert
        jmp     11f
10:     mov     byte ptr [r13], 0
        inc     r13
11:
        # getrlimit(RLIMIT_STACK) will give all of the stack below where Linux's start puts its top.
        lea     rax, [r13+9216]
        and     rax, -4096
        sub     rax, r12
        sub     rax, 8192
        mov     [rbx+16], rax

        mov     rsp, rbp
        xor     eax, eax
        xor     ecx, ecx
        xor     edx, edx
        jmp     linux_start

# Converts the UTF-16 string at rcx to UTF-8 at r13, stores its address at rdi and advances both.
# A string that doesn't fit is left empty. Keeps rbx, rsi, rdi (moved on), rbp and r12-r15.
convert:
        sub     rsp, 0x48
        mov     [rdi], r13
        add     rdi, 8
        mov     r8, rcx                     # lpWideCharStr
        mov     ecx, CP_UTF8
        xor     edx, edx                    # dwFlags
        mov     r9d, -1                     # cchWideChar: up to the null
        mov     [rsp+0x20], r13             # lpMultiByteStr
        mov     rax, [rsp+0x48+0x08+F_LIMIT]
        sub     rax, r13
        cmp     rax, 1
        jle     2f                          # full: with no room, Windows would only say how much it needs
        mov     [rsp+0x28], rax             # cbMultiByte
        mov     qword ptr [rsp+0x30], 0     # lpDefaultChar
        mov     qword ptr [rsp+0x38], 0     # lpUsedDefaultChar
        call    [r15+IAT_WideCharToMultiByte]
        test    eax, eax
        jnz     1f
        mov     byte ptr [r13], 0
        mov     eax, 1
1:      add     r13, rax
        add     rsp, 0x48
        ret
2:      mov     byte ptr [r13], 0           # all that follow share this one
        add     rsp, 0x48
        ret

# Says it on standard error, or in a message box if there is none.
old_processor:
        mov     ecx, -12                    # STD_ERROR_HANDLE
        call    [r15+IAT_GetStdHandle]
        lea     rcx, [rax-1]
        cmp     rcx, -3                     # neither 0 nor -1
        ja      1f
        mov     rcx, rax
        lea     rdx, [rip+old_text]
        mov     r8d, offset old_text_end - old_text
        lea     r9, [rsp+F_ARGC]
        mov     qword ptr [rsp+0x20], 0
        call    [r15+IAT_WriteFile]
        jmp     2f
1:      lea     rcx, [rip+old_user32]
        call    [r15+IAT_LoadLibraryA]
        test    rax, rax
        jz      2f
        mov     rcx, rax
        lea     rdx, [rip+old_box]
        call    [r15+IAT_GetProcAddress]
        test    rax, rax
        jz      2f
        xor     ecx, ecx
        lea     rdx, [rip+old_text]
        lea     r8, [rip+old_title]
        mov     r9d, 0x10                   # MB_ICONERROR
        call    rax
2:      mov     ecx, 0xc000001d             # STATUS_ILLEGAL_INSTRUCTION, as it would have ended
        call    [r15+IAT_ExitProcess]
        ud2
old_text:
        .ascii  "This program needs a newer processor, one with AVX2: Intel Core from 2013 on, or AMD Ryzen.\r\n"
old_text_end:
        .byte   0
old_user32:     .asciz "user32.dll"
old_box:        .asciz "MessageBoxA"
old_title:      .asciz "This PC can't run the program"

failed:
        mov     ecx, 1
        call    [r15+IAT_ExitProcess]
        ud2

linux_start:
