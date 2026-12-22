/* Copyright 2026 Qubitpage
 * SPDX-License-Identifier: Apache-2.0
 *
 * x86-64 Linux's system calls on ARM64 Linux, which has other numbers, has only the newer of two calls that do the same,
 * and lays out a few structures and flags otherwise. No relocations, no C library and no data of its own that changes. */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;
typedef int i32;

static inline i64 call6(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f) {
    register i64 x8 __asm__("x8") = n;
    register i64 x0 __asm__("x0") = a;
    register i64 x1 __asm__("x1") = b;
    register i64 x2 __asm__("x2") = c;
    register i64 x3 __asm__("x3") = d;
    register i64 x4 __asm__("x4") = e;
    register i64 x5 __asm__("x5") = f;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}
#define C(n, a, b, c, d) call6(n, (i64)(a), (i64)(b), (i64)(c), (i64)(d), 0, 0)

#define HERE (-100)     /* AT_FDCWD */
#define ENOSYS 38
#define EINVAL 22
#define EFAULT 14

/* What has the same arguments and meaning: x86-64's number, then ARM64's. */
static const u16 SAME[][2] = {
    {0, 63}, {1, 64}, {3, 57}, {8, 62}, {9, 222}, {10, 226}, {11, 215}, {13, 134}, {14, 135}, {16, 29}, {17, 67}, {18, 68},
    {19, 65}, {20, 66}, {24, 124}, {25, 216}, {26, 227}, {27, 232}, {28, 233}, {32, 23}, {35, 101}, {39, 172}, {40, 71},
    {41, 198}, {42, 203}, {43, 202}, {44, 206}, {45, 207}, {46, 211}, {47, 212}, {48, 210}, {49, 200}, {50, 201}, {51, 204},
    {52, 205}, {53, 199}, {54, 208}, {55, 209}, {59, 221}, {60, 93}, {61, 260}, {62, 129}, {63, 160}, {73, 32}, {74, 82},
    {75, 83}, {76, 45}, {77, 46}, {79, 17}, {80, 49}, {81, 50}, {91, 52}, {93, 55}, {95, 166}, {96, 169}, {97, 163}, {98, 165},
    {99, 179}, {102, 174}, {104, 176}, {107, 175}, {108, 177}, {109, 154}, {110, 173}, {112, 157}, {121, 155}, {124, 156},
    {131, 132}, {140, 141}, {141, 140}, {149, 228}, {150, 229}, {157, 167}, {160, 164}, {162, 81}, {186, 178}, {200, 130},
    {202, 98}, {203, 122}, {204, 123}, {217, 61}, {221, 223}, {228, 113}, {229, 114}, {230, 115}, {231, 94}, {234, 131},
    {247, 95}, {258, 34}, {260, 54}, {263, 35}, {264, 38}, {265, 37}, {266, 36}, {267, 78}, {268, 53}, {269, 48}, {270, 72},
    {271, 73}, {272, 97}, {275, 76}, {276, 77}, {277, 84}, {280, 88}, {283, 85}, {285, 47}, {286, 86}, {287, 87}, {288, 242},
    {289, 74}, {290, 19}, {291, 20}, {292, 24}, {293, 59}, {294, 26}, {295, 69}, {296, 70}, {302, 261}, {306, 267}, {309, 168},
    {316, 276}, {318, 278}, {319, 279}, {324, 283}, {325, 284}, {326, 285}, {332, 291},
};

/* x86-64 has O_DIRECTORY 0x10000, O_NOFOLLOW 0x20000, O_DIRECT 0x4000 and O_LARGEFILE 0x8000; ARM64 swaps the pairs. */
static u64 swap_flags(u64 f) {
    return (f & ~0x3c000ul) | (f & 0x30000) >> 2 | (f & 0xc000) << 2;
}

static u32 rd32(const u8 *p) { return *(const u32 *)p; }
static u64 rd64(const u8 *p) { return *(const u64 *)p; }
static void wr32(u8 *p, u32 v) { *(u32 *)p = v; }
static void wr64(u8 *p, u64 v) { *(u64 *)p = v; }

/* ARM64's struct stat to x86-64's. They have the same layout from the size on. */
static i64 give_stat(i64 r, const u8 *s, u8 *out) {
    if (r < 0) return r;
    wr64(out, rd64(s));
    wr64(out + 8, rd64(s + 8));
    wr64(out + 16, rd32(s + 20));       /* links */
    wr32(out + 24, rd32(s + 16));       /* mode */
    wr32(out + 28, rd32(s + 24));
    wr32(out + 32, rd32(s + 28));
    wr32(out + 36, 0);
    wr64(out + 40, rd64(s + 32));
    wr64(out + 48, rd64(s + 48));
    wr64(out + 56, rd32(s + 56));
    for (u32 i = 64; i < 120; i += 8) wr64(out + i, rd64(s + i));
    for (u32 i = 120; i < 144; i += 8) wr64(out + i, 0);
    return r;
}

/* Whether Linux is older than 5.4. On such phones Android may be 10, which ends an app that makes a newer call. */
static int is_old(void) {
    char names[6 * 65];
    if (C(160, names, 0, 0, 0) < 0) return 0;   /* uname */
    const char *p = names + 2 * 65;
    u32 part[2] = {0, 0};
    for (u32 i = 0; i < 2; i++, p++)
        while (*p >= '0' && *p <= '9') part[i] = part[i] * 10 + (u32)(*p++ - '0');
    return part[0] < 5 || (part[0] == 5 && part[1] < 4);
}

/* statx from stat. It has no time of creation. */
static i64 old_statx(i64 folder, i64 path, i64 flags, u8 *out) {
    u8 s[128] __attribute__((aligned(8)));
    i64 r = C(79, folder, path, s, flags & 0x1900);
    if (r < 0) return r;
    for (u32 i = 0; i < 256; i += 8) wr64(out + i, 0);
    wr32(out, 0x7ff);
    wr32(out + 4, rd32(s + 56));        /* block size */
    wr32(out + 16, rd32(s + 20));       /* links */
    wr64(out + 20, rd64(s + 24));       /* user, group */
    *(u16 *)(out + 28) = (u16)rd32(s + 16);
    wr64(out + 32, rd64(s + 8));        /* inode */
    wr64(out + 40, rd64(s + 48));
    wr64(out + 48, rd64(s + 64));
    static const u8 TIMES[3][2] = {{64, 72}, {112, 88}, {96, 104}};
    for (u32 i = 0; i < 3; i++) {
        wr64(out + TIMES[i][0], rd64(s + TIMES[i][1]));
        wr32(out + TIMES[i][0] + 8, rd32(s + TIMES[i][1] + 8));
    }
    for (u32 i = 0; i < 2; i++) {
        u64 device = rd64(s + (i ? 0 : 32));
        wr32(out + 128 + 8 * i, (u32)(device >> 8 & 0xfff));
        wr32(out + 132 + 8 * i, (u32)((device & 0xff) | (device >> 12 & 0xfff00)));
    }
    return 0;
}

/* epoll_event is 12 bytes on x86-64 and 16 on ARM64. */
#define MOST_EVENTS 64
static i64 epoll_wait(i64 fd, u8 *out, i64 most, i64 timeout, i64 mask, i64 size) {
    u8 events[16 * MOST_EVENTS] __attribute__((aligned(8)));
    most = (i32)most;                   /* Linux takes the lower half only, and there is room for 64 */
    if (most <= 0) return -EINVAL;
    i64 n = call6(22, fd, (i64)events, most < MOST_EVENTS ? most : MOST_EVENTS, timeout, mask, size);
    for (i64 i = 0; i < n; i++) {
        wr32(out + 12 * i, rd32(events + 16 * i));
        wr32(out + 12 * i + 4, rd32(events + 16 * i + 8));
        wr32(out + 12 * i + 8, rd32(events + 16 * i + 12));
    }
    return n;
}

/* Android has no /etc/resolv.conf: only its own C library may ask it for the phone's name servers. A program that looks for
 * the file there finds two public ones. */
static i64 open_resolv(i64 r, const char *path) {
    static const char NAME[] = "/etc/resolv.conf", TEXT[] = "nameserver 1.1.1.1\nnameserver 8.8.8.8\n";
    if (r != -2) return r;
    for (u32 i = 0; i < sizeof NAME; i++)
        if (path[i] != NAME[i]) return r;
    if (C(48, HERE, "/system/build.prop", 0, 0) == -2) return r;
    i64 f = C(279, NAME + 5, 1, 0, 0);  /* memfd_create, closed on exec */
    if (f < 0) return r;
    C(64, f, TEXT, sizeof TEXT - 1, 0);
    C(62, f, 0, 0, 0);
    return f;
}

__attribute__((used)) i64 emulate(i64 n, const i64 *a) {
    u8 stat[128] __attribute__((aligned(8)));
    n = (i32)n;
    switch (n) {
    case 2: return C(56, HERE, a[0], swap_flags((u64)a[1]), a[2]);          /* open */
    case 85: return C(56, HERE, a[0], 0x241, a[1]);                         /* creat */
    case 257:                                                               /* openat */
        return open_resolv(C(56, a[0], a[1], swap_flags((u64)a[2]), a[3]), (const char *)a[1]);
    case 4: return give_stat(C(79, HERE, a[0], stat, 0), stat, (u8 *)a[1]); /* stat */
    case 6: return give_stat(C(79, HERE, a[0], stat, 0x100), stat, (u8 *)a[1]);
    case 5: return give_stat(C(80, a[0], stat, 0, 0), stat, (u8 *)a[1]);    /* fstat */
    case 262: return give_stat(C(79, a[0], a[1], stat, a[3]), stat, (u8 *)a[2]);
    case 7: {                                                               /* poll */
        i64 t[2] = {(i32)a[2] / 1000, (i64)((i32)a[2] % 1000) * 1000000};
        return call6(73, a[0], a[1], (i32)a[2] < 0 ? 0 : (i64)t, 0, 0, 0);
    }
    case 21: return C(48, HERE, a[0], a[1], 0);                             /* access */
    case 22: return C(59, a[0], 0, 0, 0);                                   /* pipe */
    case 33: {                                                              /* dup2 */
        if ((i32)a[0] != (i32)a[1]) return C(24, a[0], a[1], 0, 0);
        i64 r = C(25, a[0], 1, 0, 0);
        return r < 0 ? r : (i32)a[1];
    }
    case 57: return C(220, 17, 0, 0, 0);                                    /* fork */
    case 72: {                                                              /* fcntl: the flags of an open file */
        if ((i32)a[1] == 4) return C(25, a[0], 4, swap_flags((u64)a[2]), 0);
        i64 r = C(25, a[0], a[1], a[2], 0);
        return (i32)a[1] == 3 && r >= 0 ? (i64)swap_flags((u64)r) : r;
    }
    case 82: return C(38, HERE, a[0], HERE, a[1]);                          /* rename */
    case 83: return C(34, HERE, a[0], a[1], 0);                             /* mkdir */
    case 84: return C(35, HERE, a[0], 0x200, 0);                            /* rmdir */
    case 86: return call6(37, HERE, a[0], HERE, a[1], 0, 0);                /* link */
    case 87: return C(35, HERE, a[0], 0, 0);                                /* unlink */
    case 88: return C(36, a[0], HERE, a[1], 0);                             /* symlink */
    case 89: return C(78, HERE, a[0], a[1], a[2]);                          /* readlink */
    case 90: return C(53, HERE, a[0], a[1], 0);                             /* chmod */
    case 92: return call6(54, HERE, a[0], a[1], a[2], 0, 0);                /* chown */
    case 94: return call6(54, HERE, a[0], a[1], a[2], 0x100, 0);            /* lchown */
    case 111: return C(155, 0, 0, 0, 0);                                    /* getpgrp */
    case 213: return C(20, 0, 0, 0, 0);                                     /* epoll_create */
    case 232: return epoll_wait(a[0], (u8 *)a[1], a[2], a[3], 0, 8);
    case 281: return epoll_wait(a[0], (u8 *)a[1], a[2], a[3], a[4], a[5]);
    case 233: {                                                             /* epoll_ctl */
        u64 event[2] = {0, 0};
        if (a[3]) {
            event[0] = rd32((const u8 *)a[3]);
            event[1] = rd32((const u8 *)a[3] + 4) | (u64)rd32((const u8 *)a[3] + 8) << 32;
        }
        return C(21, a[0], a[1], a[2], a[3] ? (i64)event : 0);
    }
    case 327: case 328:                                                     /* preadv2, pwritev2 */
        /* An Android app may not make these before Android 13, but may make those that they stand for here. */
        if (a[3] == -1 && a[5] == 0) return C(n == 327 ? 65 : 66, a[0], a[1], a[2], 0);
        return call6(n == 327 ? 286 : 287, a[0], a[1], a[2], a[3], a[4], a[5]);
    case 284: return C(19, a[0], 0, 0, 0);                                  /* eventfd */
    }
    if (n == 332 && is_old()) return old_statx(a[0], a[1], a[2], (u8 *)a[4]);
    if (n >= 424 && is_old()) return -ENOSYS;
    if (n >= 424) return call6(n, a[0], a[1], a[2], a[3], a[4], a[5]);      /* one number everywhere */
    for (u32 i = 0; i < sizeof SAME / sizeof SAME[0]; i++)
        if (SAME[i][0] == n) return call6(SAME[i][1], a[0], a[1], a[2], a[3], a[4], a[5]);
    return -ENOSYS;
}

/* The compiler may call these for a structure's copy. */
__attribute__((used)) void *memset(void *p, int c, u64 n) { u8 *b = p; while (n--) *b++ = (u8)c; return p; }
__attribute__((used)) void *memcpy(void *d, const void *s, u64 n) { u8 *x = d; const u8 *y = s; while (n--) *x++ = *y++; return d; }
