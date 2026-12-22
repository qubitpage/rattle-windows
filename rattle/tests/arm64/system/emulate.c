/* Copyright 2026 Qubitpage
 * SPDX-License-Identifier: Apache-2.0
 *
 * What CBMC proves of compiler/backend/arm64/asm/emu.c (see run.sh), for all arguments and all that Linux may answer. The structures and flags are those of Linux's own
 * headers for the two processors. `call6` stands for Linux: it notes what it was asked, and writes any bytes where that call may write. */
#define stat x86_stat
#define __old_kernel_stat x86_old_stat
#include X86_STAT
#undef stat
#undef __old_kernel_stat
#define stat arm_stat
#include ARM_STAT
#undef stat

typedef unsigned char U8; typedef unsigned int U32; typedef unsigned long U64; typedef long I64; typedef int I32;
_Bool any_bool(void); long any_long(void); int any_int(void); U8 any_byte(void);
static _Bool is_poll; static long asked[8][7]; static int times; static long answers[8];
static void fill(void *p, U64 n) { __CPROVER_assert(__CPROVER_w_ok(p, n), "Linux may write there"); __CPROVER_havoc_slice(p, n); }
static long call6(long n, long a, long b, long c, long d, long e, long f) {
    __CPROVER_assert(times < 8, "few calls");
    long *it = asked[times]; it[0] = n; it[1] = a; it[2] = b; it[3] = c; it[4] = d; it[5] = e; it[6] = f;
    long r = any_long(); __CPROVER_assume(r >= -4095);
    if (n == 79) fill((void *)c, sizeof(struct arm_stat));
    if (n == 80) fill((void *)b, sizeof(struct arm_stat));
    if (n == 22) { __CPROVER_assume(r <= (int)c); if (r > 0) fill((void *)b, 16 * (U64)r); }
    if (n == 160) {     /* the release is as in 5.10.43: one or two digits, a point, one to three digits, a point, and anything */
        fill((void *)a, 390); char *p = (char *)a + 2 * 65; int i = any_int(), j = any_int(); __CPROVER_assume(1 <= i && i <= 2 && 1 <= j && j <= 3);
        for (int k = 0; k < 7; k++) { if (k < i || i < k && k < i + 1 + j) __CPROVER_assume('0' <= p[k] && p[k] <= '9'); if (k == i || k == i + 1 + j) p[k] = '.'; }
    }
    if (n == 73 && c && is_poll) __CPROVER_assert(__CPROVER_r_ok((void *)c, 16), "Linux may read the time");
    if (n == 21 && d) __CPROVER_assert(__CPROVER_r_ok((void *)d, 16), "Linux may read the event");
    if (n == 279) __CPROVER_assume(r < 1 << 20);
    answers[times++] = r; return r;
}
#include "emu_without_call.c"

/* The bytes that Linux gave, for the first `fill` of 128 of them. */
void check_stat(void) {
    struct arm_stat s; struct x86_stat out; long r = any_long(); __CPROVER_havoc_object(&s); __CPROVER_havoc_object(&out); struct x86_stat was = out; __CPROVER_assume(s.st_blksize >= 0); /* Linux gives no negative one */
    __CPROVER_assert(sizeof s == 128 && sizeof out == 144, "the sizes"); long got = give_stat(r, (U8 *)&s, (U8 *)&out); __CPROVER_assert(got == r, "the answer is kept");
    if (r < 0) { __CPROVER_assert(out.st_ino == was.st_ino && out.st_size == was.st_size && out.st_mode == was.st_mode, "nothing is written where it failed"); return; }
#define SAME_FIELD(name) __CPROVER_assert(out.name == s.name, #name)
    SAME_FIELD(st_dev); SAME_FIELD(st_ino); SAME_FIELD(st_nlink); SAME_FIELD(st_mode); SAME_FIELD(st_uid); SAME_FIELD(st_gid); SAME_FIELD(st_rdev); SAME_FIELD(st_size); SAME_FIELD(st_blksize); SAME_FIELD(st_blocks);
    SAME_FIELD(st_atime); SAME_FIELD(st_atime_nsec); SAME_FIELD(st_mtime); SAME_FIELD(st_mtime_nsec); SAME_FIELD(st_ctime); SAME_FIELD(st_ctime_nsec);
    __CPROVER_assert(out.__pad0 == 0 && out.__unused[0] == 0 && out.__unused[1] == 0 && out.__unused[2] == 0, "the rest is 0");
}

/* The flags of an open file: O_DIRECTORY, O_NOFOLLOW, O_DIRECT and O_LARGEFILE have other bits, and all the others have the same. */
void check_flags(void) {
    static const U64 X[4] = {X86_DIRECTORY, X86_NOFOLLOW, X86_DIRECT, X86_LARGEFILE}, A[4] = {ARM_DIRECTORY, ARM_NOFOLLOW, ARM_DIRECT, ARM_LARGEFILE};
    U64 f = (U64)any_long(), rest = ~(X[0] | X[1] | X[2] | X[3]), g = swap_flags(f);
    for (int k = 0; k < 4; k++) { __CPROVER_assert(!(f & X[k]) == !(g & A[k]), "each flag is ARM64's"); __CPROVER_assert(!(f & A[k]) == !(swap_flags(f) & X[k]), "and back"); }
    __CPROVER_assert((f & rest) == (g & rest), "the others are kept"); __CPROVER_assert(swap_flags(g) == f, "twice is once more the same");
}

struct __attribute__((packed)) x86_event { U32 events; U64 data; };
struct arm_event { U32 events; U64 data; };
void check_events(void) {
    static struct x86_event out[70]; long most = any_long(); __CPROVER_assume((I32)most <= 70 && most == (I32)most); struct x86_event was = out[69];
    long n = epoll_wait(any_long(), (U8 *)out, most, any_long(), 0, 8);
    __CPROVER_assert(n <= 64 && (n <= most || n < 0), "no more than was asked for"); __CPROVER_assert(times == (most > 0), "one call"); if (most > 0) __CPROVER_assert(asked[0][0] == 22 && (asked[0][3] == most || asked[0][3] == 64) && asked[0][3] <= most, "epoll_pwait with room for each");
}
void check_control(void) {
    struct x86_event e; __CPROVER_havoc_object(&e); long a[6] = {any_long(), any_long(), any_long(), any_bool() ? (long)&e : 0, 0, 0}; emulate(233, a);
    __CPROVER_assert(times == 1 && asked[0][0] == 21 && asked[0][1] == a[0] && asked[0][2] == a[1] && asked[0][3] == a[2] && !asked[0][4] == !a[3], "epoll_ctl");
}
void check_poll(void) { is_poll = 1; long a[6] = {any_long(), any_long(), any_long(), 0, 0, 0}; emulate(7, a); __CPROVER_assert(times == 1 && asked[0][0] == 73 && asked[0][1] == a[0] && asked[0][2] == a[1] && !asked[0][3] == ((I32)a[2] < 0), "ppoll: no time where it is negative"); }

/* All of it: any arguments, with room where a call reads or writes, for the call whose number run.sh gives as CALL. */
void check_all(void) {
    static U8 one[1024], two[1024]; __CPROVER_havoc_object(one); __CPROVER_havoc_object(two); one[1023] = two[1023] = 0; long n = CALL, a[6] = {any_long(), any_long(), any_long(), any_long(), any_long(), any_long()}; I32 k = (I32)n;
    if (k == 4 || k == 5 || k == 6) a[1] = (long)one;
    if (k == 257) a[1] = (long)one;
    if (k == 63) a[0] = (long)one;
    if (k == 262) a[2] = (long)one;
    if (k == 232 || k == 281) { a[1] = (long)one; }
    if (k == 233 && a[3]) a[3] = (long)one;
    if (k == 332) a[4] = (long)one;
    long r = emulate(n, a);
    if (k >= 424 && times == 2) __CPROVER_assert(asked[1][0] == k && asked[1][1] == a[0] && asked[1][6] == a[5], "the newer calls have one number");
    if (k == 0 || k == 1) __CPROVER_assert(times == 1 && asked[0][0] == 63 + k && asked[0][1] == a[0] && asked[0][2] == a[1] && asked[0][3] == a[2] && r == answers[0], "read and write");
    if (k == 9) __CPROVER_assert(times == 1 && asked[0][0] == 222 && asked[0][4] == a[3] && asked[0][5] == a[4] && asked[0][6] == a[5] && r == answers[0], "mmap");
}
