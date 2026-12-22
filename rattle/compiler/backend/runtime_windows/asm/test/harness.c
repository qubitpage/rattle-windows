#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>
#include <wchar.h>
#include <intrin.h>
#include "imports.h"
#include "blobs.h"

extern long long linux_call(void *blob, void *iat, long long nr, long long a1, long long a2, long long a3,
                            long long a4, long long a5, long long a6);
extern long long clone_call(void *blob, void *iat, void *child_stack, void (*child_main)(void));

static uint64_t *iat;   /* cell[0]: emu.c's state, cell[1]: the TLS index, then the table */
static uint64_t *cell;
static unsigned char *disp;
static int failures;
#define SYS(nr,a,b,c,d,e,f) linux_call(disp, cell, nr, (long long)(a),(long long)(b),(long long)(c),(long long)(d),(long long)(e),(long long)(f))
#define CHECK(cond, ...) do { if (cond) printf("ok   "); else { printf("FAIL "); failures++; } printf(__VA_ARGS__); printf("\n"); fflush(stdout); } while (0)

static LONG WINAPI on_fault(EXCEPTION_POINTERS *e) {
    uint64_t a = (uint64_t)e->ExceptionRecord->ExceptionAddress;
    printf("FAULT code=%08lx at %llx (dispatch+0x%llx) info=%llx,%llx rsp=%llx rcx=%llx rdx=%llx r8=%llx r12=%llx r13=%llx r14=%llx r15=%llx\n",
        e->ExceptionRecord->ExceptionCode, a, a - (uint64_t)disp,
        e->ExceptionRecord->NumberParameters > 0 ? e->ExceptionRecord->ExceptionInformation[0] : 0,
        e->ExceptionRecord->NumberParameters > 1 ? e->ExceptionRecord->ExceptionInformation[1] : 0,
        e->ContextRecord->Rsp, e->ContextRecord->Rcx, e->ContextRecord->Rdx, e->ContextRecord->R8,
        e->ContextRecord->R12, e->ContextRecord->R13, e->ContextRecord->R14, e->ContextRecord->R15);
    fflush(stdout);
    ExitProcess(9);
    return EXCEPTION_CONTINUE_SEARCH;
}

static void make_iat(void) {
    cell = VirtualAlloc(0, 4096, MEM_COMMIT|MEM_RESERVE, PAGE_READWRITE);
    iat = cell + 2;
    int slot = 0, dll = 0;
    for (int i = 0; i < IMPORT_COUNT; i++) {
        if (IMPORTS[i].dll != dll) { slot++; dll = IMPORTS[i].dll; }
        HMODULE m = LoadLibraryA(DLLS[IMPORTS[i].dll]);
        void *p = m ? (void*)GetProcAddress(m, IMPORTS[i].name) : 0;
        if (!p) printf("note: %s!%s missing\n", DLLS[IMPORTS[i].dll], IMPORTS[i].name);
        iat[slot++] = (uint64_t)p;
    }
}

/* W must lie on the thread's own, committed stack: Windows' __chkstk probes down from the TEB's
   stack limit, so a stack elsewhere faults. The tests run on a thread whose 4 MiB stack is committed. */
static void set_windows_stack(void) {
    volatile char here;
    uint64_t w = ((uint64_t)&here - 65536) & ~15ull;
    memset((void*)w, 0, 0x40);
    static DWORD index = 0xffffffff;       /* one slot for all the threads; the first call is the main thread's */
    if (index == 0xffffffff) cell[1] = index = TlsAlloc();
    TlsSetValue(index, (void*)w);
}

static volatile LONG child_ran;
static volatile LONG futex_word;
static void child_main(void) {
    InterlockedExchange(&child_ran, 1);
    InterlockedExchange(&futex_word, 1);
    SYS(202, &futex_word, 1 | 128, 1, 0, 0, 0);       // wake one
    SYS(60, 0, 0, 0, 0, 0, 0);                         // exit this thread
}

static volatile int linux_argc = -1;
static char linux_seen[512];
void __stdcall check_linux_stack(uint64_t *sp) {
    linux_argc = (int)sp[0];
    char **argv = (char**)(sp + 1);
    char **envp = argv + linux_argc + 1;
    int envc = 0; while (envp[envc]) envc++;
    char *last = envc ? envp[envc - 1] : argv[linux_argc - 1];
    char *path = last + strlen(last) + 1;
    uint64_t w = (uint64_t)TlsGetValue((DWORD)cell[1]);
    snprintf(linux_seen, sizeof linux_seen, "argc=%d argv0=%s argv1=%s envc=%d path=%s aux=%llu,%llu rlimit=%llu MiB sp16=%d",
             linux_argc, argv[0], linux_argc > 1 ? argv[1] : "-", envc, path,
             (unsigned long long)envp[envc + 1], (unsigned long long)envp[envc + 2],
             (unsigned long long)(((uint64_t*)w)[2] >> 20), (int)(((uint64_t)sp & 15) == 0));
    printf("prestart: %s\n", linux_seen); fflush(stdout);
    ExitProcess(failures ? 1 : 0);
}

/* Helpers for what two threads do at once. */
static int big_ends[2]; static volatile long drained;
static DWORD WINAPI drain(void *u) {
    set_windows_stack(); Sleep(200);
    static char b[4096]; long long n;
    while (drained < 300000 && (n = SYS(0, big_ends[0], b, sizeof b, 0, 0, 0)) > 0) drained += (long)n;
    return 0;
}
static long long shared_file; static volatile long wrong_reads;
static DWORD WINAPI read_at(void *which) {
    set_windows_stack();
    int k = (int)(long long)which;
    for (int i = 0; i < 20000; i++) {
        unsigned v = 0; long long at = (i * 7 + k * 1000) % 65536;
        if (SYS(17, shared_file, &v, 4, at * 4, 0, 0) != 4 || v != at) InterlockedIncrement(&wrong_reads);
    }
    return 0;
}
static int port_now; static volatile long served;
static DWORD WINAPI client(void *u) {
    set_windows_stack();
    unsigned char a[16] = {2, 0, port_now >> 8, port_now & 255, 127, 0, 0, 1};
    long long s = SYS(41, 2, 1 | 0x80000, 0, 0, 0, 0); char b[16];
    if (SYS(42, s, a, 16, 0, 0, 0) == 0 && SYS(44, s, "ping", 4, 0x4000, 0, 0) == 4 && SYS(45, s, b, 16, 0, 0, 0) == 4 && !memcmp(b, "pong", 4)) served = 1;
    SYS(3, s, 0, 0, 0, 0, 0);
    return 0;
}
static int __stdcall mixed(double a, int b, double c, long long d, int e) { return a == 1.5 && b == 7 && c == -2.25 && d == 1LL << 40 && e == 5; }

#include "fuzz.h"
static int old_wanted; static unsigned fuzz_count; static uint64_t fuzz_seed;
static DWORD WINAPI tests(void *unused) {
    AddVectoredExceptionHandler(1, on_fault);
    make_iat();
    disp = VirtualAlloc(0, sizeof DISPATCH, MEM_COMMIT|MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    memcpy(disp, DISPATCH, sizeof DISPATCH);
    set_windows_stack();
    if (fuzz_count) ExitProcess(fuzz(fuzz_seed, fuzz_count));

    /* Letters typed at a console, read in pieces that cut them. */
    if (!GetConsoleWindow() && !AllocConsole()) printf("no console\n");
    HANDLE keys = CreateFileW(L"CONIN$", GENERIC_READ | GENERIC_WRITE, 3, 0, 3, 0, 0);
    SetStdHandle(STD_INPUT_HANDLE, keys);
    { const wchar_t *t = L"\x0103\x0219z\r"; INPUT_RECORD in[8] = {0}; DWORD put = 0;
      for (int i = 0; i < 8; i++) { in[i].EventType = KEY_EVENT; in[i].Event.KeyEvent.bKeyDown = !(i & 1); in[i].Event.KeyEvent.wRepeatCount = 1; in[i].Event.KeyEvent.uChar.UnicodeChar = t[i / 2]; if (t[i / 2] == 13) in[i].Event.KeyEvent.wVirtualKeyCode = VK_RETURN; }
      if (keys != INVALID_HANDLE_VALUE && WriteConsoleInputW(keys, in, 8, &put) && put == 8) {
        char typed[16] = {0}; long long n = SYS(0, 0, typed, 3, 0, 0, 0), m = SYS(0, 0, typed + 3, 9, 0, 0, 0);
        CHECK(n == 3 && m == 4 && !memcmp(typed, "\xc4\x83\xc8\x99z\r\n", 7), "letters typed at a console: %lld + %lld bytes", n, m);
      } else printf("no console input: %lu\n", GetLastError()); }

    long long r = SYS(9, 0, 1 << 20, 3, 0x22, -1, 0);
    CHECK(r > 0 && (r & 0xfff) == 0, "mmap 1 MiB -> %llx", r);
    printf("(madvise next)\n"); fflush(stdout);
    char *m = (char*)r; m[0] = 7; m[(1 << 20) - 1] = 9;
    CHECK(SYS(28, m, 1 << 20, 4, 0, 0, 0) == 0 && m[0] == 0 && m[(1 << 20) - 1] == 0, "madvise DONTNEED zeroes");
    m[5] = 1;
    CHECK(SYS(11, m, 1 << 20, 0, 0, 0, 0) == 0, "munmap");
    MEMORY_BASIC_INFORMATION mbi; VirtualQuery(m, &mbi, sizeof mbi);
    CHECK(mbi.State != MEM_COMMIT, "munmap decommitted (state %lx)", mbi.State);
    CHECK(mbi.State == MEM_FREE, "munmap of a whole mapping gives its addresses back");
    r = SYS(9, 0, 1 << 20, 3, 0x22, -1, 0); m = (char*)r;
    SYS(11, m, 1 << 19, 0, 0, 0, 0); m[1 << 19] = 5; VirtualQuery(m, &mbi, sizeof mbi);
    CHECK(mbi.State == MEM_RESERVE && m[1 << 19] == 5, "munmap of the first half keeps the second");
    SYS(11, m + (1 << 19), 1 << 19, 0, 0, 0, 0);
    CHECK(SYS(25, 0, 0, 0, 0, 0, 0) == -12, "mremap refused");
    long long nul = SYS(257, -100, "/dev/null", 0, 0, 0, 0);
    CHECK(nul >= 3 && SYS(0, nul, m, 4, 0, 0, 0) == 0 && SYS(8, nul, 0, 0, 0, 0, 0) == 0 && SYS(1, nul, "a", 1, 0, 0, 0) == -9, "/dev/null");
    SYS(3, nul, 0, 0, 0, 0, 0);

    long long ts[2] = {0, 0};
    CHECK(SYS(228, 0, ts, 0, 0, 0, 0) == 0 && ts[0] > 1700000000 && ts[1] >= 0 && ts[1] < 1000000000, "clock REALTIME %lld.%09lld", ts[0], ts[1]);
    long long t1[2], t2[2];
    SYS(228, 1, t1, 0, 0, 0, 0);
    long long req[2] = {0, 20000000};
    CHECK(SYS(35, req, 0, 0, 0, 0, 0) == 0, "nanosleep 20 ms");
    SYS(228, 1, t2, 0, 0, 0, 0);
    long long ns = (t2[0] - t1[0]) * 1000000000 + (t2[1] - t1[1]);
    CHECK(ns >= 15000000 && ns < 500000000, "clock MONOTONIC advanced %lld ns", ns);

    unsigned char info[112]; memset(info, 0xff, sizeof info);
    CHECK(SYS(99, info, 0, 0, 0, 0, 0) == 0 && *(uint64_t*)(info + 32) > (64ull << 20), "sysinfo total %llu MiB", *(uint64_t*)(info + 32) >> 20);
    uint64_t lim[2];
    CHECK(SYS(97, 3, lim, 0, 0, 0, 0) == 0, "getrlimit %llu", lim[0]);
    CHECK(SYS(14, 3, info, 0, 8, 0, 0) == -22, "rt_sigprocmask probe gives EINVAL");
    CHECK(SYS(13, 13, 0, 0, 8, 0, 0) == 0, "rt_sigaction ignored");
    CHECK(SYS(1, 1, "write: hello\n", 13, 0, 0, 0) == 13, "write to stdout");
    struct { const char *b; long long n; } iov[2] = {{"writev: ", 8}, {"two parts\n", 10}};
    CHECK(SYS(20, 2, iov, 2, 0, 0, 0) == 18, "writev to stderr");
    CHECK(SYS(1, 7, "x", 1, 0, 0, 0) == -9, "bad descriptor");
    CHECK(SYS(24, 0, 0, 0, 0, 0, 0) == 0, "sched_yield");
    unsigned char rnd[32] = {0};
    CHECK(SYS(318, rnd, 32, 0, 0, 0, 0) == 32, "getrandom 32 bytes (%02x%02x%02x%02x)", rnd[0], rnd[1], rnd[2], rnd[3]);
    CHECK(SYS(999, 0, 0, 0, 0, 0, 0) == -38, "unknown call gives ENOSYS");

    volatile LONG word = 5;
    CHECK(SYS(202, &word, 0 | 128, 4, 0, 0, 0) == 0, "futex wait returns at once if the value differs");
    long long timeout[2] = {0, 50000000};
    SYS(228, 1, t1, 0, 0, 0, 0);
    r = SYS(202, &word, 0 | 128, 5, timeout, 0, 0);
    SYS(228, 1, t2, 0, 0, 0, 0);
    ns = (t2[0] - t1[0]) * 1000000000 + (t2[1] - t1[1]);
    CHECK(r == -110 && ns >= 40000000, "futex wait times out (%lld, %lld ms)", r, ns / 1000000);

    /* Files, through emu.c. */
    char cwd[512];
    r = SYS(79, cwd, sizeof cwd, 0, 0, 0, 0);
    CHECK(r > 0 && cwd[0] == '/', "getcwd -> %s", cwd);
    SYS(84, "rt-dir/sub", 0, 0, 0, 0, 0); SYS(87, "rt-dir/a.txt", 0, 0, 0, 0, 0); SYS(87, "rt-dir/b.txt", 0, 0, 0, 0, 0); SYS(84, "rt-dir", 0, 0, 0, 0, 0);
    CHECK(SYS(83, "rt-dir", 0755, 0, 0, 0, 0) == 0, "mkdir");
    CHECK(SYS(83, "rt-dir", 0755, 0, 0, 0, 0) == -17, "mkdir again gives EEXIST");
    long long fd = SYS(257, -100, "rt-dir/a.txt", 0x41 | 0x200, 0644, 0, 0);   /* O_WRONLY|O_CREAT|O_TRUNC */
    CHECK(fd >= 3, "openat create -> fd %lld", fd);
    CHECK(SYS(1, fd, "hello, file\n", 12, 0, 0, 0) == 12, "write to the file");
    CHECK(SYS(18, fd, "HELLO", 5, 0, 0, 0) == 5, "pwrite at 0");
    CHECK(SYS(8, fd, 0, 1, 0, 0, 0) == 12, "lseek SEEK_CUR stays at 12 after pwrite");
    CHECK(SYS(3, fd, 0, 0, 0, 0, 0) == 0, "close");
    CHECK(SYS(3, fd, 0, 0, 0, 0, 0) == -9, "close again gives EBADF");
    fd = SYS(257, 0xffffff9cLL, "rt-dir/a.txt", 0, 0, 0, 0);
    char buf[64] = {0};
    CHECK(SYS(0, fd, buf, 64, 0, 0, 0) == 12 && memcmp(buf, "HELLO, file\n", 12) == 0, "read back: %.11s", buf);
    CHECK(SYS(0, fd, buf, 64, 0, 0, 0) == 0, "read at the end gives 0");
    unsigned char stx[256];
    CHECK(SYS(5, fd, stx, 0, 0, 0, 0) == 0 && *(uint64_t*)(stx + 48) == 12 && (*(uint32_t*)(stx + 24) & 0170000) == 0100000, "fstat: regular file of 12 bytes");
    CHECK(SYS(332, 0xffffff9cLL, "rt-dir", 0, 0x7ff, stx, 0) == 0 && (*(uint16_t*)(stx + 28) & 0170000) == 0040000, "statx: a directory");
    CHECK(SYS(332, -100, "rt-dir/none", 0, 0x7ff, stx, 0) == -2, "statx of a missing file gives ENOENT");
    SYS(3, fd, 0, 0, 0, 0, 0);
    CHECK(SYS(82, "rt-dir/a.txt", "rt-dir/b.txt", 0, 0, 0, 0) == 0, "rename");
    CHECK(SYS(83, "rt-dir/sub", 0755, 0, 0, 0, 0) == 0, "mkdir sub");
    long long dfd = SYS(257, -100, "rt-dir", 0x10000, 0, 0, 0);
    CHECK(dfd >= 3, "open the directory -> fd %lld", dfd);
    unsigned char dents[4096]; int names = 0, found_b = 0, found_sub = 0;
    for (;;) {
        long long n = SYS(217, dfd, dents, sizeof dents, 0, 0, 0);
        if (n <= 0) break;
        for (long long at = 0; at < n; at += *(uint16_t*)(dents + at + 16)) {
            const char *name = (const char*)dents + at + 19; names++;
            if (!strcmp(name, "b.txt") && dents[at + 18] == 8) found_b = 1;
            if (!strcmp(name, "sub") && dents[at + 18] == 4) found_sub = 1;
        }
    }
    CHECK(names == 4 && found_b && found_sub, "getdents64: . .. b.txt sub (%d names)", names);
    long long f2 = SYS(257, dfd, "b.txt", 0, 0, 0, 0);
    CHECK(f2 >= 3 && SYS(0, f2, buf, 5, 0, 0, 0) == 5, "openat relative to a directory fd");
    SYS(3, f2, 0, 0, 0, 0, 0);
    CHECK(SYS(263, dfd, "sub", 0x200, 0, 0, 0) == 0, "unlinkat AT_REMOVEDIR");
    CHECK(SYS(263, dfd, "b.txt", 0, 0, 0, 0) == 0, "unlinkat a file");
    SYS(3, dfd, 0, 0, 0, 0, 0);
    CHECK(SYS(84, "rt-dir", 0, 0, 0, 0, 0) == 0, "rmdir");
    int ends[2];
    CHECK(SYS(293, ends, 0, 0, 0, 0, 0) == 0, "pipe2 -> %d %d", ends[0], ends[1]);
    CHECK(SYS(1, ends[1], "through", 7, 0, 0, 0) == 7 && SYS(0, ends[0], buf, 64, 0, 0, 0) == 7, "a pipe carries bytes");
    long long d = SYS(32, ends[1], 0, 0, 0, 0, 0);
    CHECK(d >= 3, "dup -> %lld", d);
    SYS(3, d, 0, 0, 0, 0, 0); SYS(3, ends[0], 0, 0, 0, 0, 0); SYS(3, ends[1], 0, 0, 0, 0, 0);
    unsigned char mask[128];
    CHECK(SYS(204, 0, sizeof mask, mask, 0, 0, 0) == 8 && (mask[0] & 1), "sched_getaffinity");
    unsigned char uts[390];
    CHECK(SYS(63, uts, 0, 0, 0, 0, 0) == 0 && !strcmp((char*)uts, "Windows") && !strcmp((char*)uts + 260, "x86_64"), "uname: %s %s", uts, uts + 65);
    CHECK(SYS(16, 1, 0x5401, 0, 0, 0, 0) == 0 || SYS(16, 1, 0x5401, 0, 0, 0, 0) == -25, "ioctl TCGETS answers");

    /* A write to a full pipe waits for this program's other thread. */
    SYS(293, big_ends, 0, 0, 0, 0, 0);
    HANDLE dr = CreateThread(0, 1 << 20, drain, 0, 0, 0);
    static char much[300000];
    long long wrote = SYS(1, big_ends[1], much, sizeof much, 0, 0, 0);
    CHECK(wrote == 300000 && WaitForSingleObject(dr, 5000) == 0 && drained == 300000, "300,000 bytes through a pipe to another thread");
    CHECK(SYS(17, big_ends[0], buf, 4, 0, 0, 0) == -29, "pread of a pipe gives ESPIPE");
    /* Reads at an offset, from four threads, on one descriptor. */
    static unsigned numbers[65536]; for (unsigned i = 0; i < 65536; i++) numbers[i] = i;
    shared_file = SYS(257, -100, "rt-numbers", 0x42 | 0x200, 0644, 0, 0);
    SYS(1, shared_file, numbers, sizeof numbers, 0, 0, 0);
    HANDLE four[4]; for (long long i = 0; i < 4; i++) four[i] = CreateThread(0, 1 << 20, read_at, (void *)i, 0, 0);
    WaitForMultipleObjects(4, four, 1, INFINITE);
    CHECK(wrong_reads == 0, "80,000 reads at an offset from 4 threads (%ld wrong)", wrong_reads);
    long long when[4] = {1700000000, 0, 1600000000, 500000000};
    CHECK(SYS(280, shared_file, 0, when, 0, 0, 0) == 0 && SYS(5, shared_file, stx, 0, 0, 0, 0) == 0 && *(int64_t*)(stx + 88) == 1600000000 && *(int64_t*)(stx + 96) == 500000000, "futimens sets the time");
    CHECK(SYS(91, shared_file, 0444, 0, 0, 0, 0) == 0 && SYS(5, shared_file, stx, 0, 0, 0, 0) == 0 && (*(uint32_t*)(stx + 24) & 0777) == 0444, "fchmod makes it read-only");
    CHECK(SYS(90, "rt-numbers", 0644, 0, 0, 0, 0) == 0 && SYS(5, shared_file, stx, 0, 0, 0, 0) == 0 && (*(uint32_t*)(stx + 24) & 0777) == 0644, "chmod takes it back");
    SYS(3, shared_file, 0, 0, 0, 0, 0); SYS(87, "rt-numbers", 0, 0, 0, 0, 0);

    /* The files of names, and sockets. */
    static char text[65536];
    fd = SYS(257, -100, "/etc/resolv.conf", 0, 0, 0, 0);
    r = SYS(0, fd, text, sizeof text - 1, 0, 0, 0);
    CHECK(fd >= 3 && r >= 0 && SYS(3, fd, 0, 0, 0, 0, 0) == 0, "/etc/resolv.conf: %.40s", text);
    fd = SYS(257, -100, "/etc/hosts", 0, 0, 0, 0);
    r = SYS(0, fd, text, sizeof text - 1, 0, 0, 0); if (r > 0) text[r] = 0;
    CHECK(r > 0 && strstr(text, "127.0.0.1 localhost") && SYS(0, fd, text, 9, 0, 0, 0) == 0, "/etc/hosts");
    SYS(3, fd, 0, 0, 0, 0, 0);
    long long ls = SYS(41, 2, 1 | 0x80000, 0, 0, 0, 0);
    unsigned char sa[128] = {2, 0, 0, 0, 127, 0, 0, 1}; int sl = 16;
    CHECK(ls >= 3 && SYS(49, ls, sa, 16, 0, 0, 0) == 0 && SYS(50, ls, 5, 0, 0, 0, 0) == 0, "socket, bind, listen");
    CHECK(SYS(51, ls, sa, &sl, 0, 0, 0) == 0 && sl == 16 && (port_now = sa[2] << 8 | sa[3]) > 0, "getsockname: port %d", port_now);
    CreateThread(0, 1 << 20, client, 0, 0, 0);
    sl = 16; long long cs = SYS(288, ls, sa, &sl, 0x80000, 0, 0);
    CHECK(cs >= 3 && sa[4] == 127, "accept4 -> %lld", cs);
    CHECK(SYS(45, cs, buf, 64, 0, 0, 0) == 4 && !memcmp(buf, "ping", 4) && SYS(1, cs, "pong", 4, 0, 0, 0) == 4, "receive and answer");
    CHECK(SYS(0, cs, buf, 64, 0, 0, 0) == 0 && served, "the client got it and closed");
    struct { int fd; short want, got; } pf = {(int)ls, 1, 0};
    CHECK(SYS(7, &pf, 1, 30, 0, 0, 0) == 0, "poll: no one waits");
    int one = 1;
    CHECK(SYS(16, ls, 0x5421, &one, 0, 0, 0) == 0 && SYS(288, ls, 0, 0, 0, 0, 0) == -11, "accept without waiting gives EAGAIN");
    SYS(3, cs, 0, 0, 0, 0, 0); SYS(3, ls, 0, 0, 0, 0, 0);
    cs = SYS(41, 2, 1, 0, 0, 0, 0); sa[2] = 0; sa[3] = 1;
    CHECK(SYS(42, cs, sa, 16, 0, 0, 0) == -111, "no server gives ECONNREFUSED");
    SYS(3, cs, 0, 0, 0, 0, 0);
    CHECK(SYS(42, 1, sa, 16, 0, 0, 0) == -88, "connect of a file gives ENOTSOCK");
    { double x = 1.5, z = -2.25; unsigned long long m[5]; memcpy(&m[0], &x, 8); m[1] = 7; memcpy(&m[2], &z, 8); m[3] = 1ull << 40; m[4] = 5;
      CHECK(SYS(0x7002, mixed, m, 5, 0, 0, 0) == 1, "win32_call with floating-point arguments"); }

    /* Windows' own functions, and a window whose messages come back as events. */
    long long user32 = SYS(0x7000, "user32.dll", 0, 0, 0, 0, 0);
    CHECK(user32 > 0, "win32_library user32");
    long long metrics = SYS(0x7001, user32, "GetSystemMetrics", 0, 0, 0, 0);
    CHECK(metrics > 0 && SYS(0x7001, user32, "NoSuchFunction", 0, 0, 0, 0) == -2, "win32_symbol");
    long long k32 = SYS(0x7000, "kernel32.dll", 0, 0, 0, 0, 0);
    unsigned long long args[16] = {0};
    long long pid = SYS(0x7002, SYS(0x7001, k32, "GetCurrentProcessId", 0, 0, 0, 0), args, 0, 0, 0, 0);
    CHECK(pid == (long long)GetCurrentProcessId(), "win32_call GetCurrentProcessId -> %lld", pid);
    long long proc = SYS(0x7003, 0, 0, 0, 0, 0, 0);
    CHECK(proc > 0 && SYS(0x7003, 0, 0, 0, 0, 0, 0) == proc, "win32_window_procedure");
    WNDCLASSW wc = {0};
    wc.lpfnWndProc = (WNDPROC)proc; wc.hInstance = GetModuleHandleW(0); wc.lpszClassName = L"RattleTest";
    args[0] = (unsigned long long)&wc;
    long long atom = SYS(0x7002, SYS(0x7001, user32, "RegisterClassW", 0, 0, 0, 0), args, 1, 0, 0, 0);
    CHECK(atom > 0, "RegisterClassW through win32_call");
    unsigned long long cw[12] = {0, (unsigned long long)L"RattleTest", (unsigned long long)L"Rattle", 0x00CF0000, 10, 10, 300, 200, 0, 0, (unsigned long long)wc.hInstance, 0};
    long long window = SYS(0x7002, SYS(0x7001, user32, "CreateWindowExW", 0, 0, 0, 0), cw, 12, 0, 0, 0);
    CHECK(window > 0, "CreateWindowExW (12 arguments) -> %llx", window);
    unsigned char ev[32]; int created = 0;
    while (SYS(0x7004, ev, 0, 0, 0, 0, 0) == 1) if (*(uint64_t*)(ev + 8) == 1 && *(uint64_t*)ev == (uint64_t)window) created = 1;
    CHECK(created, "WM_CREATE came back as an event");
    PostMessageW((HWND)window, 0x8001, 7, 9);
    MSG msg; int seen = 0;
    while (PeekMessageW(&msg, 0, 0, 0, 1)) DispatchMessageW(&msg);
    while (SYS(0x7004, ev, 0, 0, 0, 0, 0) == 1) if (*(uint64_t*)(ev + 8) == 0x8001 && *(uint64_t*)(ev + 16) == 7 && *(uint64_t*)(ev + 24) == 9) seen = 1;
    CHECK(seen, "a posted message came back with its arguments");
    SYS(0x7005, 1, 0, 0, 0, 0, 0); SendMessageW((HWND)window, WM_CLOSE, 0, 0);
    CHECK(IsWindow((HWND)window), "a window stays when its program handles WM_CLOSE");
    SYS(0x7005, 0, 0, 0, 0, 0, 0); SendMessageW((HWND)window, WM_CLOSE, 0, 0);
    CHECK(!IsWindow((HWND)window), "and closes by itself otherwise");
    int quit = 0;
    while (PeekMessageW(&msg, 0, 0, 0, 1)) if (msg.message == WM_QUIT) quit = 1;
    CHECK(quit, "destroying the window ends the message loop");
    while (SYS(0x7004, ev, 0, 0, 0, 0, 0) == 1) {}

    unsigned char *stack = VirtualAlloc(0, 1 << 20, MEM_COMMIT|MEM_RESERVE, PAGE_READWRITE);
    r = clone_call(disp, cell, stack + (1 << 20), child_main);
    CHECK(r == 1, "clone returns in the parent");
    for (int i = 0; i < 200 && !futex_word; i++) { long long ten[2] = {0, 10000000}; SYS(202, &futex_word, 0 | 128, 0, ten, 0, 0); }
    CHECK(child_ran == 1, "the child ran on its own stack and woke the parent");
    Sleep(50);

    // The prestart blob, followed by a stub where Linux's start code would be.
    unsigned char *pre = VirtualAlloc(0, 8192, MEM_COMMIT|MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    memcpy(pre, PRESTART, sizeof PRESTART);
    /* "old" as the argument: asks for what no processor has, to see what an old one says. */
    if (old_wanted) for (unsigned i = 0; i + 4 < sizeof PRESTART; i++) { unsigned v; memcpy(&v, pre + i, 4); if (v == 0x38c01000) { v = 0xffffffff; memcpy(pre + i, &v, 4); } }
    unsigned char *p = pre + sizeof PRESTART;
    *p++ = 0x48; *p++ = 0x89; *p++ = 0xe1;                       // mov rcx, rsp
    *p++ = 0x48; *p++ = 0xb8; uint64_t f = (uint64_t)check_linux_stack; memcpy(p, &f, 8); p += 8; // movabs rax, f
    *p++ = 0x48; *p++ = 0x83; *p++ = 0xe4; *p++ = 0xf0;         // and rsp, -16
    *p++ = 0x48; *p++ = 0x83; *p++ = 0xec; *p++ = 0x20;         // sub rsp, 32
    *p++ = 0xff; *p++ = 0xd0;                                    // call rax
    printf("failures before prestart: %d\n", failures); fflush(stdout);
    void (*entry)(void *) = (void (*)(void *))pre;
    // Enter as Windows would: rcx = the import table (the Rattle prefix's job).
    ((void (*)(void *))entry)(cell);
    return 2;
}

int main(int argc, char **argv) {
    old_wanted = argc > 1 && !strcmp(argv[1], "old");
    if (argc > 3 && !strcmp(argv[1], "fuzz")) { fuzz_seed = strtoull(argv[2], 0, 10); fuzz_count = strtoul(argv[3], 0, 10); }
    HANDLE t = CreateThread(0, 4 << 20, tests, 0, 0, 0);   /* commits 4 MiB */
    WaitForSingleObject(t, INFINITE);
    return 3;
}
