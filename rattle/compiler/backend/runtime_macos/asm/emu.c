/* Copyright 2026 Qubitpage
 * SPDX-License-Identifier: Apache-2.0
 *
 * Linux's system calls for the runtime and std, by functions of macOS and iOS. The program hands over what x86-64 Linux would
 * get, and gets what that would give: the numbers of the calls, the flags, the errors and the layouts are all Linux's. */
#include "system.h"

#define HERE (-100)             /* Linux's AT_FDCWD */
enum { EPERM = 1, ENOENT = 2, EINTR = 4, EBADF = 9, EAGAIN = 11, ENOMEM = 12, EFAULT = 14, EEXIST = 17, EISDIR = 21, EINVAL = 22,
       ENOTTY = 25, ENOSPC = 28, ERANGE = 34, ENAMETOOLONG = 36, ENOSYS = 38, ENODATA = 61, ENOPROTOOPT = 92, EOPNOTSUPP = 95,
       EAFNOSUPPORT = 97, ETIMEDOUT = 110 };

static u16 rd16(const u8 *p) { return *(const u16 *)p; }
static u32 rd32(const u8 *p) { return *(const u32 *)p; }
static u64 rd64(const u8 *p) { return *(const u64 *)p; }
static void wr16(u8 *p, u16 v) { *(u16 *)p = v; }
static void wr32(u8 *p, u32 v) { *(u32 *)p = v; }
static void wr64(u8 *p, u64 v) { *(u64 *)p = v; }
static void copy(u8 *to, const u8 *from, u64 n) { for (u64 i = 0; i < n; i++) to[i] = from[i]; }
static void zero(u8 *p, u64 n) { for (u64 i = 0; i < n; i++) p[i] = 0; }
static u64 length(const char *s) { u64 n = 0; while (s[n]) n++; return n; }
static int same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }

/* ---------------------------------------------------------------- the state */

#define PAGE 16384ul
#define STACK_BYTES (64ul << 20)        /* The main thread's. macOS gives memory only to what is touched. */
#define ABOVE_PATH (9216 + 8192)        /* What Linux's start assumes above the program's path, and some. */
#define SYSTEM_STACK_BYTES (512ul << 10)        /* Each other thread's, for the system's functions. */
#define MOST_FILES 65536
#define BUCKETS 64

enum { EVENT = 1, TIMER, SIGNALS, EPOLL };

/* What an epoll watches, by descriptor. */
typedef struct { u32 events; u32 is_on; u64 data; } Watched;

/* What macOS has no descriptor for. Each is a kqueue, so that others can wait for it. */
typedef struct Special {
    u32 kind, users;
    u32 lock, is_semaphore;
    u64 count;                          /* Of an eventfd. */
    u64 first, every;                   /* Of a timerfd, in ns. */
    u64 is_absolute, clock;
    Watched *watched;                   /* Of an epoll. */
    i32 kq;                             /* The descriptor it was made with. */
    struct Special *next;               /* The next epoll. */
} Special;

/* A thread that waits for a word, on its own stack. */
typedef struct Waiter { u64 ready[6]; u32 *word; u32 is_woken; struct Waiter *next; } Waiter;

typedef struct { u64 lock[8], ready[6]; Waiter *first; } Bucket;        /* A pthread_mutex_t and a pthread_cond_t. */

struct State {
    u64 stack_limit;
    u32 is_library, is_done;
    i32 status;
    u32 lock;
    char *temporary;                    /* The folder for temporary files. */
    Special **special;                  /* By descriptor. */
    Special *epolls;
    Bucket whole;                       /* Of a library's caller. */
    Bucket buckets[BUCKETS];
};

static void take(System *t, u32 *lock) {
    while (__atomic_exchange_n(lock, 1, __ATOMIC_ACQUIRE)) t->sched_yield();
}
static void give(u32 *lock) { __atomic_store_n(lock, 0, __ATOMIC_RELEASE); }

static void *memory(System *t, u64 size) {
    void *p = t->mmap(0, (size + PAGE - 1) & -PAGE, 3, 0x1002, -1, 0);
    return (i64)p == -1 ? 0 : p;
}

/* ---------------------------------------------------------------- errors */

static i64 failure(System *t) {
    static const u8 FROM_35[] = {
        11, 115, 114, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111,
        40, 36, 112, 113, 39, 11, 87, 122, 116, 66, 5, 5, 5, 5, 5, 37, 38, 22, 5, 5, 5, 5, 75, 5, 8, 5, 5, 125, 43, 42, 84, 61, 74,
        72, 61, 63, 67, 71, 62, 95, 5, 131, 130, 12,
    };
    i32 e = *t->__error();
    if (e == 11) return -35;            /* EDEADLK */
    if (e < 35) return e > 0 ? -e : -5;
    u32 k = (u32)e - 35;
    return k < sizeof FROM_35 ? -(i64)FROM_35[k] : -5;
}
#define TRY(it) ({ i64 r_ = (it); r_ == -1 ? failure(t) : r_; })

/* ---------------------------------------------------------------- memory and threads */

static i64 map(System *t, const i64 *a) {
    if (a[1] <= 0) return -EINVAL;
    i32 flags = (a[3] & 1 ? 1 : 0) | (a[3] & 2 ? 2 : 0) | (a[3] & 0x10 ? 0x10 : 0) | (a[3] & 0x20 ? 0x1000 : 0);
    void *p = t->mmap((void *)a[0], (u64)a[1], (i32)a[2] & 7, flags, a[3] & 0x20 ? -1 : (i32)a[4], a[3] & 0x20 ? 0 : a[5]);
    return (i64)p == -1 ? failure(t) : (i64)p;
}

static i64 wait_word(System *t, u32 *word, u32 value, const Time *timeout) {
    u64 ns = 0;
    if (timeout) {
        if (timeout->s < 0 || (u64)timeout->ns >= 1000000000) return -EINVAL;
        /* 100 years are as good as no end, and the product can't overflow. */
        if (timeout->s > 3153600000) timeout = 0;
        else ns = (u64)timeout->s * 1000000000 + (u64)timeout->ns;
        if (timeout && ns == 0) return __atomic_load_n(word, __ATOMIC_SEQ_CST) == value ? -ETIMEDOUT : -EAGAIN;
    }
    if (t->os_sync_wait_on_address && t->os_sync_wait_on_address_with_timeout && t->os_sync_wake_by_address_all && t->os_sync_wake_by_address_any) {
        i32 r = timeout ? t->os_sync_wait_on_address_with_timeout(word, value, 4, 0, 32, ns) : t->os_sync_wait_on_address(word, value, 4, 0);
        return r < 0 ? failure(t) : 0;
    }
    /* An older system has no such functions, so each thread that waits is in a list. */
    Bucket *b = &t->state->buckets[((u64)word >> 2) % BUCKETS];
    i64 r = 0;
    t->pthread_mutex_lock(b->lock);
    if (__atomic_load_n(word, __ATOMIC_SEQ_CST) != value) r = -EAGAIN;
    else {
        Waiter own;
        own.word = word;
        own.is_woken = 0;
        own.next = 0;
        t->pthread_cond_init(own.ready, 0);
        Waiter **last = &b->first;
        while (*last) last = &(*last)->next;
        *last = &own;
        if (!timeout) while (!own.is_woken) t->pthread_cond_wait(own.ready, b->lock);
        else if (t->pthread_cond_timedwait_relative_np(own.ready, b->lock, timeout) && !own.is_woken) r = -ETIMEDOUT;
        if (!own.is_woken)
            for (Waiter **w = &b->first; *w; w = &(*w)->next)
                if (*w == &own) { *w = own.next; break; }
        t->pthread_cond_destroy(own.ready);
    }
    t->pthread_mutex_unlock(b->lock);
    return r;
}

static i64 wake_word(System *t, u32 *word, u32 count) {
    if (count == 0) return 0;
    if (t->os_sync_wait_on_address && t->os_sync_wait_on_address_with_timeout && t->os_sync_wake_by_address_all && t->os_sync_wake_by_address_any) {
        if (count > 16) t->os_sync_wake_by_address_all(word, 4, 0);
        else while (count-- && t->os_sync_wake_by_address_any(word, 4, 0) >= 0) {}
        return 0;
    }
    Bucket *b = &t->state->buckets[((u64)word >> 2) % BUCKETS];
    t->pthread_mutex_lock(b->lock);
    for (Waiter **w = &b->first; *w && count;) {
        Waiter *it = *w;
        if (it->word != word) { w = &it->next; continue; }
        *w = it->next;
        it->is_woken = 1;
        count--;
        t->pthread_cond_broadcast(it->ready);   /* It goes on only once this lets go of the lock. */
    }
    t->pthread_mutex_unlock(b->lock);
    return 0;
}

static i64 start_thread(System *t, void *(*run)(void *), void *with, u64 stack) {
    u64 attributes[8];                  /* pthread_attr_t */
    void *id;
    if (t->pthread_attr_init(attributes)) return -ENOMEM;
    t->pthread_attr_setdetachstate(attributes, 2);
    t->pthread_attr_setstacksize(attributes, stack);
    i32 e = t->pthread_create(&id, attributes, run, with);
    t->pthread_attr_destroy(attributes);
    return e ? -EAGAIN : 1;
}

__attribute__((used)) i64 new_thread(System *t, void *(*run)(void *), void *with) {
    return start_thread(t, run, with, SYSTEM_STACK_BYTES);
}

__attribute__((used)) void end_thread(System *t, void *stack, u64 size) {
    if (size) t->munmap(stack, size);
    t->pthread_exit(0);
}

/* In a library, the program's end must not be the app's. Its other threads end at their next system call. */
static void end_all(System *t, i32 status) {
    State *s = t->state;
    if (!s->is_library) t->_exit(status);
    t->pthread_mutex_lock(s->whole.lock);
    if (!s->is_done) {
        s->status = status & 0xff;
        __atomic_store_n(&s->is_done, 1, __ATOMIC_RELEASE);
        t->pthread_cond_broadcast(s->whole.ready);
    }
    t->pthread_mutex_unlock(s->whole.lock);
    t->pthread_exit(0);
}

/* ---------------------------------------------------------------- the start */

static int starts(const char *s, const char *with) {
    while (*with) if (*s++ != *with++) return 0;
    return 1;
}

/* Makes the first stack as Linux does: the count, the arguments, a null, the environment, a null, an empty auxiliary vector,
 * the strings, and a copy of the program's path. */
static void *first_stack(System *t, i32 argc, char **argv, char **envp) {
    State *s = memory(t, sizeof(State));
    if (!s) t->_exit(125);
    s->is_library = (u32)t->is_library;
    s->special = memory(t, MOST_FILES * 8);
    t->state = s;
    for (u32 i = 0; i <= BUCKETS; i++) {
        Bucket *b = i < BUCKETS ? &s->buckets[i] : &s->whole;
        t->pthread_mutex_init(b->lock, 0);
        t->pthread_cond_init(b->ready, 0);
    }

    u64 texts = 1, count = 0;
    for (i32 i = 0; i < argc; i++) texts += length(argv[i]) + 1;
    if (argc > 0) texts += length(argv[0]) + 1;
    for (; envp && envp[count]; count++) texts += length(envp[count]) + 1;
    u64 words = (u64)argc + count + 5;
    u64 above = (texts + ABOVE_PATH + 15) & -16ul;
    u64 all = (STACK_BYTES + above + words * 8 + PAGE - 1) & -PAGE;
    u8 *base = memory(t, all);
    if (!base) t->_exit(125);
    char *text = (char *)base + all - above;
    u64 *start = (u64 *)(((u64)text - words * 8) & -16ul), *next = start;
    *next++ = (u64)argc;
    for (i32 i = 0; i < argc; i++) {
        u64 n = length(argv[i]) + 1;
        *next++ = (u64)text;
        copy((u8 *)text, (u8 *)argv[i], n);
        text += n;
    }
    *next++ = 0;
    for (u64 i = 0; i < count; i++) {
        u64 n = length(envp[i]) + 1;
        *next++ = (u64)text;
        copy((u8 *)text, (u8 *)envp[i], n);
        if (starts(text, "TMPDIR=/")) s->temporary = text + 7;
        text += n;
    }
    *next++ = 0;
    *next++ = 0;
    *next = 0;
    if (argc > 0) copy((u8 *)text, (u8 *)argv[0], length(argv[0]) + 1), text += length(argv[0]) + 1;
    else *text++ = 0;
    s->stack_limit = (((u64)text + 9216) & -4096ul) - (u64)base - 2 * PAGE;
    return start;
}

__attribute__((used)) void *make_stack(i32 argc, char **argv, char **envp, System *t) {
    return first_stack(t, argc, argv, envp);
}

__attribute__((used)) i32 run_library(i32 argc, char **argv, System *t, void *(*run)(void *), void *code) {
    if (__atomic_exchange_n(&t->is_library, 2, __ATOMIC_ACQ_REL) != 1) return -1;     /* It can run once. */
    void *with[2] = {code, first_stack(t, argc, argv, *t->_NSGetEnviron())};
    State *s = t->state;
    if (start_thread(t, run, with, SYSTEM_STACK_BYTES) < 0) return -1;
    t->pthread_mutex_lock(s->whole.lock);
    while (!s->is_done) t->pthread_cond_wait(s->whole.ready, s->whole.lock);
    t->pthread_mutex_unlock(s->whole.lock);
    return s->status;
}

/* ---------------------------------------------------------------- files */

static i32 folder(i64 it) { return (i32)it == HERE ? -2 : (i32)it; }

static i32 open_flags(u32 f) {
    static const u32 PAIRS[][2] = {
        {0x40, 0x200}, {0x80, 0x800}, {0x100, 0x20000}, {0x200, 0x400}, {0x400, 8}, {0x800, 4}, {0x10000, 0x100000},
        {0x20000, 0x100}, {0x80000, 0x1000000},
    };
    u32 out = f & 3;
    for (u32 i = 0; i < sizeof PAIRS / 8; i++) if (f & PAIRS[i][0]) out |= PAIRS[i][1];
    if ((f & 0x101000) == 0x101000) out |= 0x80;                /* O_SYNC */
    else if (f & 0x1000) out |= 0x400000;                       /* O_DSYNC */
    if ((f & 0x200000) == 0x200000) {                           /* O_PATH: a link itself, if it isn't followed */
        out &= ~3u;
        if (f & 0x20000) out = (out & ~0x100u) | 0x200000;
    }
    return (i32)out;
}

static i64 temporary_file(System *t) {
    char path[1100];
    const char *in = t->state->temporary ? t->state->temporary : "/tmp";
    u64 n = length(in);
    if (n > 1000) return -ENAMETOOLONG;
    copy((u8 *)path, (const u8 *)in, n);
    path[n++] = '/';
    path[n++] = '.';
    u8 noise[16];
    t->arc4random_buf(noise, 16);
    for (u32 i = 0; i < 16; i++) path[n++] = (char)('a' + (noise[i] & 15));
    path[n] = 0;
    i64 fd = TRY(t->open(path, 0x1000a02, 0, 0, 0, 0, 0, 0, 0600));
    if (fd >= 0) t->unlinkat(-2, path, 0);
    return fd;
}

static i64 open_file(System *t, i64 at, const char *path, u32 flags, i64 mode) {
    if ((flags & 0x410000) == 0x410000) return -EOPNOTSUPP;     /* O_TMPFILE */
    i64 r = TRY(t->openat(folder(at), path, open_flags(flags), 0, 0, 0, 0, 0, mode & 07777));
    /* An app on iOS may not see the phone's name servers. A program that looks for them finds two public ones. */
    if ((r == -ENOENT || r == -EPERM || r == -13) && (flags & 3) == 0 && same(path, "/etc/resolv.conf")) {
        static const char TEXT[] = "nameserver 1.1.1.1\nnameserver 8.8.8.8\n";
        i64 f = temporary_file(t);
        if (f < 0) return r;
        t->write((i32)f, TEXT, sizeof TEXT - 1);
        t->lseek((i32)f, 0, 0);
        return f;
    }
    return r;
}

/* macOS's struct stat: device 0 (4 bytes), mode 4 (2), links 6 (2), inode 8, user 16, group 20, device of a special file 24,
 * times of access 32, change of contents 48, change 64 and creation 80, size 96, blocks 104, block size 112 (4). */
static void give_stat(const u8 *s, u8 *out) {
    zero(out, 144);
    wr64(out, rd32(s));
    wr64(out + 8, rd64(s + 8));
    wr64(out + 16, rd16(s + 6));
    wr32(out + 24, rd16(s + 4));
    wr32(out + 28, rd32(s + 16));
    wr32(out + 32, rd32(s + 20));
    wr64(out + 40, rd32(s + 24));
    wr64(out + 48, rd64(s + 96));
    wr64(out + 56, rd32(s + 112));
    wr64(out + 64, rd64(s + 104));
    copy(out + 72, s + 32, 48);
}

static void give_statx(const u8 *s, u8 *out) {
    zero(out, 256);
    wr32(out, 0xfff);
    wr32(out + 4, rd32(s + 112));
    wr32(out + 16, rd16(s + 6));
    wr32(out + 20, rd32(s + 16));
    wr32(out + 24, rd32(s + 20));
    wr16(out + 28, rd16(s + 4));
    wr64(out + 32, rd64(s + 8));
    wr64(out + 40, rd64(s + 96));
    wr64(out + 48, rd64(s + 104));
    static const u8 TIMES[4][2] = {{64, 32}, {80, 80}, {96, 64}, {112, 48}};
    for (u32 i = 0; i < 4; i++) {
        wr64(out + TIMES[i][0], rd64(s + TIMES[i][1]));
        wr32(out + TIMES[i][0] + 8, rd32(s + TIMES[i][1] + 8));
    }
    for (u32 i = 0; i < 2; i++) {
        u32 device = rd32(s + (i ? 0 : 24));
        wr32(out + 128 + 8 * i, device >> 24);
        wr32(out + 132 + 8 * i, device & 0xffffff);
    }
}

static i64 stat_at(System *t, i64 at, const char *path, i64 flags, u8 *s) {
    if ((flags & 0x1000) && (!path || !*path))
        return (i32)at == HERE ? TRY(t->fstatat(-2, ".", s, 0)) : TRY(t->fstat((i32)at, s));
    if (!path) return -EFAULT;
    return TRY(t->fstatat(folder(at), path, s, flags & 0x100 ? 0x20 : 0));
}

/* A folder's entries. macOS's own form of an entry is at least as long as Linux's, so what it gives fits. It has neither "."
 * nor "..", which Linux gives and every reader leaves out. */
static i64 entries(System *t, i32 fd, u8 *out, u64 size) {
    static const u8 KINDS[] = {0, 8, 4, 6, 2, 10, 12, 1};
    u8 all[16384] __attribute__((aligned(8)));
    if (size > sizeof all) size = sizeof all;
    if (size < 24) return -EINVAL;
    struct { u16 count, zero; u32 common, volume, folder, file, fork; } wanted = {5, 0, 0x8200000b, 0, 0, 0, 0};
    wanted.common = 0x80000000u | 1 | 8 | 0x02000000u;          /* what it gives, the name, the kind and the inode */
    i32 n = t->getattrlistbulk(fd, &wanted, all, size, 8);
    if (n < 0) {
        i64 e = failure(t);
        return e == -ERANGE ? -EINVAL : e;
    }
    u64 used = 0;
    const u8 *p = all;
    for (i32 k = 0; k < n; k++) {
        const u8 *name = p + 24 + (i32)rd32(p + 24);
        u32 kind = rd32(p + 32);
        u64 inode = rd32(p + 36) | (u64)rd32(p + 40) << 32, chars = length((const char *)name);
        u64 all_bytes = (19 + chars + 1 + 7) & -8ul;
        if (used + all_bytes > size) break;
        wr64(out + used, inode);
        wr64(out + used + 8, inode);
        wr16(out + used + 16, (u16)all_bytes);
        out[used + 18] = kind < sizeof KINDS ? KINDS[kind] : 0;
        zero(out + used + 19, all_bytes - 19);
        copy(out + used + 19, name, chars);
        used += all_bytes;
        p += rd32(p);
    }
    return (i64)used;
}

static i64 remove(System *t, i64 at, const char *path, i64 flags) {
    i64 r = TRY(t->unlinkat(folder(at), path, flags & 0x200 ? 0x80 : 0));
    if (r == -EPERM && !(flags & 0x200)) {
        u8 s[144] __attribute__((aligned(8)));
        if (t->fstatat(folder(at), path, s, 0x20) == 0 && (rd16(s + 4) & 0170000) == 0040000) return -EISDIR;
    }
    return r;
}

static i64 rename_at(System *t, i64 from, const char *a, i64 to, const char *b, u32 flags) {
    if (flags == 0) return TRY(t->renameat(folder(from), a, folder(to), b));
    if (flags > 2) return -EINVAL;
    return TRY(t->renameatx_np(folder(from), a, folder(to), b, flags == 1 ? 4 : 2));
}

static i64 read_link(System *t, i64 at, const char *path, char *out, i64 size) {
    if (size <= 0) return -EINVAL;
    if (!same(path, "/proc/self/exe")) return TRY(t->readlinkat(folder(at), path, out, (u64)size));
    char own[4096];
    u32 n = sizeof own;
    if (t->_NSGetExecutablePath(own, &n)) return -ENAMETOOLONG;
    /* F_GETPATH gives the name with no links in it. */
    i32 fd = t->open(own, 0x1000000, 0, 0, 0, 0, 0, 0, 0);
    if (fd >= 0) {
        char full[1024];
        if (t->fcntl(fd, 50, 0, 0, 0, 0, 0, 0, (i64)full) == 0) copy((u8 *)own, (u8 *)full, length(full) + 1);
        t->close(fd);
    }
    u64 chars = length(own);
    if (chars > (u64)size) chars = (u64)size;
    copy((u8 *)out, (u8 *)own, chars);
    return (i64)chars;
}

static i64 set_times(System *t, i64 at, const char *path, const Time *times, i64 flags) {
    Time own[2];
    if (times) {
        for (u32 i = 0; i < 2; i++) {
            own[i] = times[i];
            if (own[i].ns == 0x3fffffff) own[i].ns = -1;        /* now */
            else if (own[i].ns == 0x3ffffffe) own[i].ns = -2;   /* as it is */
            else if ((u64)own[i].ns >= 1000000000) return -EINVAL;
        }
        times = own;
    }
    if (!path) return TRY(t->futimens((i32)at, times));
    return TRY(t->utimensat(folder(at), path, times, flags & 0x100 ? 0x20 : 0));
}

/* fsync leaves the data in the drive's own memory. This asks the drive too, where it can. */
static i64 flush(System *t, i32 fd) {
    if (t->fcntl(fd, 51, 0, 0, 0, 0, 0, 0, 0) != -1) return 0;
    return TRY(t->fsync(fd));
}

/* From one file to another, at places that are given or where the files are. */
static i64 move_bytes(System *t, i32 from, i64 *from_at, i32 to, i64 *to_at, u64 count) {
    u8 part[32768];
    u64 done = 0;
    while (done < count) {
        u64 want = count - done < sizeof part ? count - done : sizeof part;
        i64 n = from_at ? t->pread(from, part, want, *from_at) : t->read(from, part, want);
        if (n < 0) return done ? (i64)done : failure(t);
        if (n == 0) break;
        i64 put = 0;
        while (put < n) {
            i64 m = to_at ? t->pwrite(to, part + put, (u64)(n - put), *to_at) : t->write(to, part + put, (u64)(n - put));
            if (m < 0) {
                i64 e = failure(t);
                if (from_at) *from_at += put;
                else t->lseek(from, put - n, 1);
                return done + (u64)put ? (i64)done + put : e;
            }
            put += m;
            if (to_at) *to_at += m;
        }
        if (from_at) *from_at += n;
        done += (u64)n;
        if ((u64)n < want) break;
    }
    return (i64)done;
}

/* readv, writev and the calls at a place. macOS has the latter only since 11, and one buffer at a time will do. */
static i64 vectors_at(System *t, i32 fd, const u64 *parts, i64 count, i64 at, int is_write) {
    if (count < 0 || count > 1024) return -EINVAL;
    if (at < 0) return -EINVAL;
    i64 done = 0;
    for (i64 i = 0; i < count; i++) {
        void *p = (void *)parts[2 * i];
        u64 n = parts[2 * i + 1];
        if (!n) continue;
        i64 r = is_write ? t->pwrite(fd, p, n, at + done) : t->pread(fd, p, n, at + done);
        if (r < 0) return done ? done : failure(t);
        done += r;
        if ((u64)r < n) break;
    }
    return done;
}

static void statfs_from(const u8 *s, u8 *out) {
    zero(out, 120);
    wr64(out, rd32(s + 60));
    wr64(out + 8, rd32(s));
    for (u32 i = 0; i < 5; i++) wr64(out + 16 + 8 * i, rd64(s + 8 + 8 * i));
    wr64(out + 56, rd64(s + 48));
    wr64(out + 64, 255);
    wr64(out + 72, rd32(s));
    wr64(out + 80, rd32(s + 64) & 0xf);
}

/* ---------------------------------------------------------------- what macOS has no descriptor for */

typedef struct { u64 ident; short filter; u16 flags; u32 fflags; i64 data; u64 udata; } Event;
enum { READ = -1, WRITE = -2, SIGNAL = -6, TIMER_ = -7, USER = -10 };
enum { ADD = 1, DELETE = 2, ONESHOT = 0x10, CLEAR = 0x20, IS_END = 0x8000, IS_ERROR = 0x4000 };

static i32 change(System *t, i32 kq, u64 ident, i32 filter, u32 flags, u32 fflags, i64 data, u64 udata) {
    Event e = {ident, (short)filter, (u16)flags, fflags, data, udata};
    return t->kevent(kq, &e, 1, 0, 0, 0);
}

static Special *special_at(System *t, i64 fd) {
    Special **all = t->state->special;
    if ((u32)fd >= MOST_FILES || !all) return 0;
    return __atomic_load_n(&all[(u32)fd], __ATOMIC_ACQUIRE);
}

static i64 set_flags(System *t, i32 fd, int is_waiting, int is_closed_on_exec) {
    if (is_closed_on_exec) t->fcntl(fd, 2, 0, 0, 0, 0, 0, 0, 1);
    i32 flags = t->fcntl(fd, 3, 0, 0, 0, 0, 0, 0, 0);
    i32 want = is_waiting ? flags & ~4 : flags | 4;
    if (flags >= 0 && want != flags) t->fcntl(fd, 4, 0, 0, 0, 0, 0, 0, want);
    return fd;
}

static i64 make_special(System *t, u32 kind, u32 flags) {
    i64 fd = TRY(t->kqueue());
    if (fd < 0) return fd;
    if (fd >= MOST_FILES) { t->close((i32)fd); return -24; }
    Special *s = memory(t, sizeof(Special));
    if (!s) { t->close((i32)fd); return -ENOMEM; }
    s->kind = kind;
    s->users = 1;
    s->kq = (i32)fd;
    s->is_semaphore = 0;
    s->clock = flags & 0x800;           /* whether a read waits */
    t->fcntl((i32)fd, 2, 0, 0, 0, 0, 0, 0, flags & 0x80000 ? 1 : 0);
    __atomic_store_n(&t->state->special[fd], s, __ATOMIC_RELEASE);
    return fd;
}

/* A descriptor that is closed leaves each epoll. */
static i64 close_file(System *t, i32 fd) {
    State *all = t->state;
    if ((u32)fd < MOST_FILES) {
        Special *s = __atomic_exchange_n(&all->special[(u32)fd], 0, __ATOMIC_ACQ_REL);
        if (__atomic_load_n(&all->epolls, __ATOMIC_ACQUIRE)) {
            take(t, &all->lock);
            for (Special *e = all->epolls; e; e = e->next) {
                take(t, &e->lock);
                if (e->watched && e->watched[(u32)fd].is_on) e->watched[(u32)fd].is_on = 0;
                give(&e->lock);
            }
            if (s && s->kind == EPOLL && s->users == 1) {
                for (Special **e = &all->epolls; *e; e = &(*e)->next)
                    if (*e == s) { *e = s->next; break; }
            }
            give(&all->lock);
        }
        if (s && __atomic_sub_fetch(&s->users, 1, __ATOMIC_ACQ_REL) == 0) {
            if (s->watched) t->munmap(s->watched, MOST_FILES * sizeof(Watched));
            t->munmap(s, PAGE);
        }
    }
    i64 r = TRY(t->close(fd));
    return r == -EINTR ? 0 : r;
}

static i64 copied(System *t, i64 from, i64 to) {
    if (to < 0) return to;
    Special *s = special_at(t, from);
    if (s && to < MOST_FILES) {
        __atomic_add_fetch(&s->users, 1, __ATOMIC_ACQ_REL);
        __atomic_store_n(&t->state->special[to], s, __ATOMIC_RELEASE);
    }
    return to;
}

static i64 event_read(System *t, i32 fd, Special *s, u8 *out, u64 size) {
    if (size < 8) return -EINVAL;
    for (;;) {
        take(t, &s->lock);
        if (s->count) {
            u64 n = s->is_semaphore ? 1 : s->count;
            s->count -= n;
            if (!s->count) change(t, fd, 1, USER, DELETE, 0, 0, 0);
            give(&s->lock);
            wr64(out, n);
            return 8;
        }
        give(&s->lock);
        if (s->clock) return -EAGAIN;
        Event e;
        if (t->kevent(fd, 0, 0, &e, 1, 0) < 0 && *t->__error() != 4) return failure(t);
    }
}

static i64 event_write(System *t, i32 fd, Special *s, const u8 *from, u64 size) {
    if (size < 8) return -EINVAL;
    u64 n = rd64(from);
    if (n == ~0ul) return -EINVAL;
    for (;;) {
        take(t, &s->lock);
        if (s->count + n >= s->count && s->count + n != ~0ul) {
            if (!s->count && n) {
                change(t, fd, 1, USER, ADD, 0, 0, 0);
                change(t, fd, 1, USER, 0, 0x01000000, 0, 0);    /* NOTE_TRIGGER */
            }
            s->count += n;
            give(&s->lock);
            return 8;
        }
        give(&s->lock);
        if (s->clock) return -EAGAIN;
        t->sched_yield();
    }
}

static u32 clock_of(i64 it) {
    static const u8 CLOCKS[] = {0, 8, 12, 16, 4, 0, 9, 6};      /* CLOCK_REALTIME, _UPTIME_RAW, ... */
    return (u64)it < sizeof CLOCKS ? CLOCKS[it] : 99;
}
static u64 now(System *t, i64 clock) {
    Time it = {0, 0};
    t->clock_gettime(clock_of(clock), &it);
    return (u64)it.s * 1000000000 + (u64)it.ns;
}

/* `is_semaphore` has a timer's clock, `count` when it goes off next, by that clock, and `every` how often. */
static i64 timer_arm(System *t, i32 fd, Special *s) {
    change(t, fd, 1, TIMER_, DELETE, 0, 0, 0);
    if (!s->count) return 0;
    u64 at = now(t, s->is_semaphore);
    i64 left = s->count > at ? (i64)(s->count - at) : 1;
    return TRY(change(t, fd, 1, TIMER_, ADD | ONESHOT, 4, left, 0));    /* NOTE_NSECONDS */
}
static void timer_get(System *t, Special *s, u64 *out) {
    u64 at = now(t, s->is_semaphore), left = s->count > at ? s->count - at : s->count ? 1 : 0;
    if (s->count && s->count <= at && s->every) left = s->every - (at - s->count) % s->every;
    out[0] = s->every / 1000000000;
    out[1] = s->every % 1000000000;
    out[2] = left / 1000000000;
    out[3] = left % 1000000000;
}
static i64 timer_set(System *t, i32 fd, Special *s, i64 flags, const u64 *new, u64 *old) {
    if (new[1] >= 1000000000 || new[3] >= 1000000000 || (i64)new[0] < 0 || (i64)new[2] < 0) return -EINVAL;
    take(t, &s->lock);
    if (old) timer_get(t, s, old);
    s->every = new[0] * 1000000000 + new[1];
    s->count = new[2] * 1000000000 + new[3];
    if (s->count && !(flags & 1)) s->count += now(t, s->is_semaphore);
    i64 r = timer_arm(t, fd, s);
    give(&s->lock);
    return r;
}
static i64 timer_read(System *t, i32 fd, Special *s, u8 *out, u64 size) {
    if (size < 8) return -EINVAL;
    for (;;) {
        take(t, &s->lock);
        u64 at = now(t, s->is_semaphore), n = 0;
        if (s->count && s->count <= at) {
            n = s->every ? (at - s->count) / s->every + 1 : 1;
            s->count = s->every ? s->count + n * s->every : 0;
            timer_arm(t, fd, s);
        }
        give(&s->lock);
        if (n) { wr64(out, n); return 8; }
        if (s->clock) return -EAGAIN;
        /* Waits as a poll of it does, and takes nothing. */
        struct { i32 fd; u16 events, given; } one = {fd, 1, 0};
        if (t->poll(&one, 1, s->count ? 1000 : -1) < 0 && *t->__error() != 4) return failure(t);
    }
}

/* Linux's numbers of signals that differ. */
static i32 signal_to(i32 n) {
    switch (n) {
    case 7: return 10; case 10: return 30; case 12: return 31; case 17: return 20; case 18: return 19; case 19: return 17;
    case 20: return 18; case 23: return 16; case 31: return 12; case 16: case 29: case 30: return 0;
    }
    return n < 32 ? n : 0;
}
static i32 signal_from(i32 n) {
    for (i32 i = 1; i < 32; i++) if (signal_to(i) == n) return i;
    return 0;
}
/* A signal that is ignored still wakes a kqueue. */
static i64 signals_make(System *t, i64 fd, u64 set, u32 flags) {
    if ((i32)fd == -1) fd = make_special(t, SIGNALS, flags);
    else if (!special_at(t, fd) || special_at(t, fd)->kind != SIGNALS) return -EINVAL;
    if (fd < 0) return fd;
    for (i32 i = 1; i < 32; i++) {
        i32 n = signal_to(i);
        if (!(set >> (i - 1) & 1) || !n || n == 9 || n == 17) continue;
        t->signal(n, (void *)1);
        change(t, (i32)fd, (u64)n, SIGNAL, ADD, 0, 0, 0);
    }
    return fd;
}
static i64 signals_read(System *t, i32 fd, Special *s, u8 *out, u64 size) {
    if (size < 128) return -EINVAL;
    static const Time NONE = {0, 0};
    for (;;) {
        Event e;
        i32 n = t->kevent(fd, 0, 0, &e, 1, s->clock ? &NONE : 0);
        if (n < 0 && *t->__error() != 4) return failure(t);
        if (n == 0) return -EAGAIN;
        if (n < 0) continue;
        zero(out, 128);
        wr32(out, (u32)signal_from((i32)e.ident));
        return 128;
    }
}

/* Each of an epoll's descriptors has one filter for reading and one for writing. */
static void watch(System *t, i32 kq, u32 fd, u32 events) {
    u32 how = events & 0x80000000u ? ADD | CLEAR : ADD;
    if (events & 0x2001) change(t, kq, fd, READ, how, 0, 0, 0);
    if (events & 4) change(t, kq, fd, WRITE, how, 0, 0, 0);
}
static void unwatch(System *t, i32 kq, u32 fd) {
    change(t, kq, fd, READ, DELETE, 0, 0, 0);
    change(t, kq, fd, WRITE, DELETE, 0, 0, 0);
}

static i64 epoll_make(System *t, u32 flags) {
    i64 fd = make_special(t, EPOLL, flags);
    if (fd < 0) return fd;
    Special *s = special_at(t, fd);
    s->watched = memory(t, MOST_FILES * sizeof(Watched));
    if (!s->watched) { close_file(t, (i32)fd); return -ENOMEM; }
    take(t, &t->state->lock);
    s->next = t->state->epolls;
    __atomic_store_n(&t->state->epolls, s, __ATOMIC_RELEASE);
    give(&t->state->lock);
    return fd;
}

static i64 epoll_change(System *t, i32 kq, i32 what, i64 fd, const u8 *event) {
    Special *s = special_at(t, kq);
    u8 stat[144] __attribute__((aligned(8)));
    if (t->fcntl((i32)fd, 1, 0, 0, 0, 0, 0, 0, 0) < 0 || t->fcntl(kq, 1, 0, 0, 0, 0, 0, 0, 0) < 0) return -EBADF;
    if (!s || s->kind != EPOLL || (i32)fd == kq) return -EINVAL;
    if ((u32)fd >= MOST_FILES) return -ENOSPC;
    if (!special_at(t, fd) && t->fstat((i32)fd, stat) == 0) {
        u32 kind = rd16(stat + 4) & 0170000;
        if (kind == 0100000 || kind == 0040000) return -EPERM;
    }
    Watched *w = &s->watched[(u32)fd];
    i64 r = 0;
    take(t, &s->lock);
    if (what == 1 && w->is_on) r = -EEXIST;
    else if (what != 1 && !w->is_on) r = -ENOENT;
    else if (what == 2) {
        w->is_on = 0;
        unwatch(t, kq, (u32)fd);
    } else if (!event) r = -EFAULT;
    else {
        if (what == 3) unwatch(t, kq, (u32)fd);
        w->events = rd32(event);
        w->data = rd32(event + 4) | (u64)rd32(event + 8) << 32;
        w->is_on = 1;
        watch(t, kq, (u32)fd, w->events);
    }
    give(&s->lock);
    return r;
}

#define MOST_EVENTS 128
static i64 epoll_wait(System *t, i32 kq, u8 *out, i32 most, const Time *timeout) {
    Special *s = special_at(t, kq);
    if (!s || s->kind != EPOLL || most <= 0) return -EINVAL;
    if (most > MOST_EVENTS) most = MOST_EVENTS;
    Event got[MOST_EVENTS];
    u64 end = timeout ? now(t, 1) + (u64)timeout->s * 1000000000 + (u64)timeout->ns : 0;
    Time left;
    for (;;) {
        if (timeout) {
            u64 at = now(t, 1), ns = end > at ? end - at : 0;
            left.s = (i64)(ns / 1000000000);
            left.ns = (i64)(ns % 1000000000);
        }
        i32 n = t->kevent(kq, 0, 0, got, most, timeout ? &left : 0);
        if (n < 0) return failure(t);
        i32 count = 0;
        u32 owners[MOST_EVENTS];
        take(t, &s->lock);
        for (i32 i = 0; i < n; i++) {
            u32 fd = (u32)got[i].ident;
            Watched *w = &s->watched[fd];
            if (!w->is_on) continue;
            u32 events = 0, wanted = w->events | 0x18;
            if (got[i].filter == READ) {
                events = 1;
                if (got[i].flags & IS_END) events |= 0x2010 | (got[i].fflags ? 8 : 0);
                /* Data that came before a socket's end can still be read, and only its other direction may be over. */
                u8 stat[144] __attribute__((aligned(8)));
                if ((got[i].flags & IS_END) && t->fstat((i32)fd, stat) == 0 && (rd16(stat + 4) & 0170000) == 0140000 && !got[i].fflags) {
                    struct { i32 fd; u16 events, given; } one = {(i32)fd, 4, 0};
                    if (t->poll(&one, 1, 0) >= 0 && !(one.given & 0x18)) events &= ~0x10u;
                }
            } else if (got[i].filter == WRITE) {
                events = 4;
                if (got[i].flags & IS_END) events |= 0x18;
            }
            events &= wanted;
            if (!events) continue;
            i32 k = 0;
            while (k < count && owners[k] != fd) k++;
            if (k < count) wr32(out + 12 * k, rd32(out + 12 * k) | events);
            else {
                owners[count] = fd;
                wr32(out + 12 * count, events);
                wr32(out + 12 * count + 4, (u32)w->data);
                wr32(out + 12 * count + 8, (u32)(w->data >> 32));
                count++;
            }
        }
        for (i32 k = 0; k < count; k++) {
            Watched *w = &s->watched[owners[k]];
            if (w->events & 0x40000000) {       /* EPOLLONESHOT: silent until it is changed */
                w->events &= 0xc0000000u;
                unwatch(t, kq, owners[k]);
            }
        }
        give(&s->lock);
        if (count || (timeout && now(t, 1) >= end)) return count;
    }
}

/* ---------------------------------------------------------------- sockets */

#define MOST_ADDRESS 128
static i64 address_to(const u8 *in, u32 size, u8 *out) {
    if (!in) return 0;
    if (size > MOST_ADDRESS || size < 2) return -EINVAL;
    u32 family = rd16(in);
    zero(out, MOST_ADDRESS);
    copy(out + 2, in + 2, size - 2);
    if (family == 1) {
        if (size == 2 || !in[2]) return -EINVAL;                /* names that are in no folder */
        if (length((char *)out + 2) >= 104) return -ENAMETOOLONG;
        size = 2 + (u32)length((char *)out + 2) + 1;
    }
    out[0] = (u8)size;
    out[1] = family == 10 ? 30 : (u8)family;
    return size;
}
static void address_from(const u8 *in, u32 got, u8 *out, u32 *size) {
    if (!out || !size) return;
    u8 own[MOST_ADDRESS + 2];
    if (got > MOST_ADDRESS) got = MOST_ADDRESS;
    zero(own, sizeof own);
    if (got >= 2) {
        copy(own + 2, in + 2, got - 2);
        wr16(own, in[1] == 30 ? 10 : in[1]);
        if (in[1] == 1) got = own[2] ? 2 + (u32)length((char *)own + 2) + 1 : 2;
    }
    copy(out, own, got < *size ? got : *size);
    *size = got;
}

static u32 message_flags(u32 f) {
    static const u8 PAIRS[][2] = {{1, 1}, {2, 2}, {4, 4}, {0x20, 0x10}};
    u32 out = 0;
    for (u32 i = 0; i < 4; i++) if (f & PAIRS[i][0]) out |= PAIRS[i][1];
    return out | (f & 0x40 ? 0x80 : 0) | (f & 0x80 ? 8 : 0) | (f & 0x100 ? 0x40 : 0);
}
static u32 message_flags_from(u32 f) {
    return (f & 1) | (f & 0x10 ? 0x20 : 0) | (f & 0x20 ? 8 : 0) | (f & 8 ? 0x80 : 0);
}

static i64 made_socket(System *t, i64 fd, u32 type) {
    if (fd < 0) return fd;
    i32 one = 1;
    t->setsockopt((i32)fd, 0xffff, 0x1022, &one, 4);            /* SO_NOSIGPIPE */
    return set_flags(t, (i32)fd, !(type & 0x800), (type & 0x80000) != 0);
}

/* An option's level and name, and how its value differs: 1 is one byte, 2 is 0 or 1, 3 is an error, 4 is a type. */
static i32 option(u32 level, u32 name, i32 *to_level, i32 *to_name) {
    static const u16 OPTIONS[][5] = {
        {1, 2, 0xffff, 4, 2}, {1, 3, 0xffff, 0x1008, 0}, {1, 4, 0xffff, 0x1007, 3}, {1, 5, 0xffff, 0x10, 2}, {1, 6, 0xffff, 0x20, 2},
        {1, 7, 0xffff, 0x1001, 0}, {1, 8, 0xffff, 0x1002, 0}, {1, 9, 0xffff, 8, 2}, {1, 10, 0xffff, 0x100, 2}, {1, 13, 0xffff, 0x1080, 0},
        {1, 15, 0xffff, 0x200, 2}, {1, 20, 0xffff, 0x1006, 0}, {1, 21, 0xffff, 0x1005, 0}, {1, 30, 0xffff, 2, 2},
        {6, 1, 6, 1, 2}, {6, 2, 6, 2, 0}, {6, 4, 6, 0x10, 0}, {6, 5, 6, 0x101, 0}, {6, 6, 6, 0x102, 0},
        {0, 1, 0, 3, 0}, {0, 2, 0, 4, 0}, {0, 32, 0, 9, 0}, {0, 33, 0, 10, 1}, {0, 34, 0, 11, 1}, {0, 35, 0, 12, 5}, {0, 36, 0, 13, 5},
        {41, 16, 41, 4, 0}, {41, 17, 41, 9, 0}, {41, 18, 41, 10, 0}, {41, 19, 41, 11, 0}, {41, 20, 41, 12, 0}, {41, 21, 41, 13, 0},
        {41, 26, 41, 27, 0},
    };
    for (u32 i = 0; i < sizeof OPTIONS / 10; i++)
        if (OPTIONS[i][0] == level && OPTIONS[i][1] == name) {
            *to_level = OPTIONS[i][2];
            *to_name = OPTIONS[i][3];
            return OPTIONS[i][4];
        }
    return -1;
}

static i64 set_option(System *t, const i64 *a) {
    i32 level, name;
    const u8 *value = (const u8 *)a[3];
    u32 size = (u32)a[4];
    if ((i32)a[1] == 6 && (i32)a[2] == 12) return 0;            /* TCP_QUICKACK is only a wish */
    if ((i32)a[1] == 6 && (i32)a[2] == 18 && size >= 4) {       /* TCP_USER_TIMEOUT, in ms: TCP_RXT_CONNDROPTIME, in s */
        i32 seconds = (i32)((rd32(value) + 999) / 1000);
        return TRY(t->setsockopt((i32)a[0], 6, 0x80, &seconds, 4));
    }
    i32 how = option((u32)a[1], (u32)a[2], &level, &name);
    if (how < 0) return -ENOPROTOOPT;
    u8 byte;
    if (how == 1 && size >= 4) { byte = (u8)rd32(value); value = &byte; size = 1; }
    if (how == 5 && size > 8) size = 8;
    return TRY(t->setsockopt((i32)a[0], level, name, value, size));
}

static i64 get_option(System *t, const i64 *a) {
    i32 level, name;
    u8 *out = (u8 *)a[3], own[64] __attribute__((aligned(8)));
    u32 *size = (u32 *)a[4], got = sizeof own;
    if ((i32)a[1] == 6 && (i32)a[2] == 12) { wr32(own, 1); got = 4; goto give_it; }
    if ((i32)a[1] == 6 && (i32)a[2] == 18) {
        if (t->getsockopt((i32)a[0], 6, 0x80, own, &got)) return failure(t);
        wr32(own, rd32(own) * 1000);
        goto give_it;
    }
    if ((i32)a[1] == 1 && (i32)a[2] == 17) {                    /* SO_PEERCRED */
        u32 user = 0, group = 0;
        if (t->getpeereid((i32)a[0], &user, &group)) return failure(t);
        if (t->getsockopt((i32)a[0], 0, 2, own, &got)) wr32(own, 0);    /* LOCAL_PEERPID */
        wr32(own + 4, user);
        wr32(own + 8, group);
        got = 12;
        goto give_it;
    }
    i32 how = option((u32)a[1], (u32)a[2], &level, &name);
    if (how < 0) return -ENOPROTOOPT;
    zero(own, sizeof own);
    if (t->getsockopt((i32)a[0], level, name, own, &got)) return failure(t);
    if (how == 1) { wr32(own, own[0]); got = 4; }
    if (how == 2) wr32(own, rd32(own) != 0);
    if (how == 3 && rd32(own)) {
        *t->__error() = (i32)rd32(own);
        wr32(own, (u32)-failure(t));
    }
give_it:
    copy(out, own, got < *size ? got : *size);
    if (got < *size) *size = got;
    return 0;
}

/* Linux's message: name 0, its size 8 (4 bytes), parts 16, their count 24, control 32, its size 40, flags 48 (4). */
typedef struct { void *name; u32 name_size; void *parts; i32 count; void *control; u32 control_size; i32 flags; } Message;
#define MOST_CONTROL 1024
static i64 send_message(System *t, i32 fd, const u8 *m, u32 flags) {
    u8 name[MOST_ADDRESS], control[MOST_CONTROL] __attribute__((aligned(8)));
    if (rd64(m + 24) > 1024) return -90;
    i64 n = address_to((const u8 *)rd64(m), rd32(m + 8), name);
    if (n < 0) return n;
    Message own = {n ? name : 0, (u32)n, (void *)rd64(m + 16), (i32)rd64(m + 24), 0, 0, 0};
    const u8 *from = (const u8 *)rd64(m + 32);
    u64 size = rd64(m + 40), at = 0, used = 0;
    while (from && at + 16 <= size) {
        u64 all = rd64(from + at);
        if (all < 16 || all > size - at || used + all > MOST_CONTROL) return -EINVAL;
        if (rd32(from + at + 8) != 1 || rd32(from + at + 12) != 1) return -EINVAL;      /* only descriptors */
        wr32(control + used, (u32)all - 4);
        wr32(control + used + 4, 0xffff);
        wr32(control + used + 8, 1);
        copy(control + used + 12, from + at + 16, all - 16);
        used += (all - 4 + 3) & -4ul;
        at += (all + 7) & -8ul;
    }
    if (used) { own.control = control; own.control_size = (u32)used; }
    return TRY(t->sendmsg(fd, &own, (i32)message_flags(flags)));
}
static i64 receive_message(System *t, i32 fd, u8 *m, u32 flags) {
    u8 name[MOST_ADDRESS], control[MOST_CONTROL] __attribute__((aligned(8)));
    if (rd64(m + 24) > 1024) return -90;
    u8 *out = (u8 *)rd64(m + 32);
    u64 room = out ? rd64(m + 40) : 0, used = 0;
    Message own = {name, MOST_ADDRESS, (void *)rd64(m + 16), (i32)rd64(m + 24), room ? control : 0, room ? (room < MOST_CONTROL ? (u32)room : MOST_CONTROL) : 0, 0};
    i64 r = TRY(t->recvmsg(fd, &own, (i32)message_flags(flags)));
    if (r < 0) return r;
    u32 given = message_flags_from((u32)own.flags), size = rd32(m + 8);
    if (rd64(m)) address_from(name, own.name_size, (u8 *)rd64(m), &size);
    wr32(m + 8, rd64(m) ? size : 0);
    for (u32 at = 0; room && at + 12 <= own.control_size;) {
        u32 all = rd32(control + at), data = all - 12;
        if (all < 12 || all > own.control_size - at) break;
        if (rd32(control + at + 4) == 0xffff && rd32(control + at + 8) == 1) {
            u32 fits = 0;
            for (u32 k = 0; k + 4 <= data; k += 4) {
                i32 one = (i32)rd32(control + at + 12 + k);
                if (used + 16 + k + 4 > room) { t->close(one); given |= 8; continue; }
                if (flags & 0x40000000) t->fcntl(one, 2, 0, 0, 0, 0, 0, 0, 1);
                wr32(out + used + 16 + k, (u32)one);
                fits = k + 4;
            }
            if (fits) {
                wr64(out + used, 16 + fits);
                wr32(out + used + 8, 1);
                wr32(out + used + 12, 1);
                used += (16 + fits + 7) & -8ul;
                if (used > room) used = room;
            }
        }
        at += (all + 3) & ~3u;
    }
    wr64(m + 40, used);
    wr32(m + 48, given);
    return r;
}

/* ---------------------------------------------------------------- the rest */

static i64 sleep(System *t, const Time *for_, Time *left) {
    return TRY(t->nanosleep(for_, left));
}

static i64 limit(System *t, u32 what, const u64 *new, u64 *old) {
    static const u8 LIMITS[] = {0, 1, 2, 3, 4, 5, 7, 8, 6, 5};
    if (what > 15) return -EINVAL;
    u64 it[2] = {0x7fffffffffffffff, 0x7fffffffffffffff};
    if (what == 3) it[0] = t->state->stack_limit;
    else if (what < sizeof LIMITS && t->getrlimit(LIMITS[what], it)) return failure(t);
    if (new) {
        u64 to[2] = {new[0] > 0x7fffffffffffffff ? 0x7fffffffffffffff : new[0], new[1] > 0x7fffffffffffffff ? 0x7fffffffffffffff : new[1]};
        if (what == 3 || what >= sizeof LIMITS) return -EPERM;
        if (t->setrlimit(LIMITS[what], to)) return failure(t);
    }
    if (old) for (u32 i = 0; i < 2; i++) old[i] = it[i] == 0x7fffffffffffffff ? ~0ul : it[i];
    return 0;
}

static i64 number_of(System *t, const char *name) {
    u64 it = 0, size = 8;
    return t->sysctlbyname(name, &it, &size, 0, 0) ? 0 : (i64)it;
}

/* A file's lock. Linux: kind 0 (2 bytes), from where 2 (2), start 8, length 16, process 24 (4). */
static i64 lock_file(System *t, i32 fd, i32 what, u8 *it) {
    static const u8 KINDS[] = {1, 3, 2};
    struct { i64 start, size; i32 process; u16 kind, whence; } own = {(i64)rd64(it + 8), (i64)rd64(it + 16), (i32)rd32(it + 24), 0, rd16(it + 2)};
    if (rd16(it) > 2) return -EINVAL;
    own.kind = KINDS[rd16(it)];
    static const u8 CALLS[] = {7, 8, 9, 92, 90, 91};
    i64 r = TRY(t->fcntl(fd, CALLS[what < 8 ? what - 5 : what - 33], 0, 0, 0, 0, 0, 0, (i64)&own));
    if (r >= 0 && (what == 5 || what == 36)) {
        wr16(it, own.kind == 1 ? 0 : own.kind == 3 ? 1 : 2);
        if (own.kind != 2) {
            wr16(it + 2, own.whence);
            wr64(it + 8, (u64)own.start);
            wr64(it + 16, (u64)own.size);
            wr32(it + 24, (u32)own.process);
        }
    }
    return r;
}

static i64 control_file(System *t, i32 fd, i32 what, i64 it) {
    Special *s = special_at(t, fd);
    switch (what) {
    case 0: return copied(t, fd, TRY(t->fcntl(fd, 0, 0, 0, 0, 0, 0, 0, it)));
    case 1030: return copied(t, fd, TRY(t->fcntl(fd, 67, 0, 0, 0, 0, 0, 0, it)));
    case 1: case 2: return TRY(t->fcntl(fd, what, 0, 0, 0, 0, 0, 0, it));
    case 3: {
        if (s) return 2 | (i64)s->clock;
        i64 f = TRY(t->fcntl(fd, 3, 0, 0, 0, 0, 0, 0, 0));
        if (f < 0) return f;
        return (f & 3) | (f & 4 ? 0x800 : 0) | (f & 8 ? 0x400 : 0) | (f & 0x80 ? 0x101000 : 0) | (f & 0x400000 ? 0x1000 : 0);
    }
    case 4:
        if (s) { s->clock = it & 0x800; return 0; }
        return TRY(t->fcntl(fd, 4, 0, 0, 0, 0, 0, 0, (it & 0x800 ? 4 : 0) | (it & 0x400 ? 8 : 0)));
    case 5: case 6: case 7: case 36: case 37: case 38: return lock_file(t, fd, what, (u8 *)it);
    }
    return -EINVAL;
}

/* Linux's termios: four words of flags, the line's kind, 19 characters. */
static i64 terminal(System *t, i32 fd, u8 *out) {
    u8 own[128] __attribute__((aligned(8)));
    if (t->tcgetattr(fd, own)) return failure(t);
    u64 local = rd64(own + 24);
    zero(out, 36);
    wr32(out, 0x500);
    wr32(out + 4, 5);
    wr32(out + 8, 0xbf);
    wr32(out + 12, (local & 0x80 ? 1 : 0) | (local & 0x100 ? 2 : 0) | (local & 8 ? 8 : 0) | (local & 0x400 ? 0x8000 : 0));
    return 0;
}

static i64 poll_files(System *t, u8 *files, u32 count, i32 ms) {
    /* An event of Linux's that macOS doesn't know stays out, and returns as it was. */
    u16 wanted[256];
    if (count > 256) return TRY(t->poll(files, count, ms));
    for (u32 i = 0; i < count; i++) {
        wanted[i] = rd16(files + 8 * i + 4);
        wr16(files + 8 * i + 4, wanted[i] & 0xc7);
    }
    i64 r = TRY(t->poll(files, count, ms));
    for (u32 i = 0; i < count; i++) {
        if (r > 0 && (rd16(files + 8 * i + 6) & 0x10) && (wanted[i] & 0x2000)) wr16(files + 8 * i + 6, rd16(files + 8 * i + 6) | 0x2000);
        wr16(files + 8 * i + 4, wanted[i]);
    }
    return r;
}
static i32 in_ms(const Time *it) {
    if (!it) return -1;
    if (it->s > 2000000) return 2000000000;
    return (i32)(it->s * 1000 + (it->ns + 999999) / 1000000);
}

static i64 read_file(System *t, i32 fd, u8 *out, u64 size) {
    Special *s = special_at(t, fd);
    if (s) switch (s->kind) {
    case EVENT: return event_read(t, fd, s, out, size);
    case TIMER: return timer_read(t, fd, s, out, size);
    case SIGNALS: return signals_read(t, fd, s, out, size);
    default: return -EINVAL;
    }
    /* macOS refuses more than 2 GiB at a time, and Linux gives a part. */
    return TRY(t->read(fd, out, size > 0x7ffff000 ? 0x7ffff000 : size));
}
static i64 write_file(System *t, i32 fd, const u8 *from, u64 size) {
    Special *s = special_at(t, fd);
    if (s) return s->kind == EVENT ? event_write(t, fd, s, from, size) : -EINVAL;
    return TRY(t->write(fd, from, size > 0x7ffff000 ? 0x7ffff000 : size));
}

static i64 names_of_system(System *t, u8 *out) {
    char own[5 * 256];
    if (t->uname(own)) return failure(t);
    zero(out, 6 * 65);
    for (u32 i = 0; i < 5; i++) {
        u64 n = length(own + 256 * i);
        copy(out + 65 * i, (u8 *)own + 256 * i, n < 64 ? n : 64);
    }
    return 0;
}

__attribute__((used)) i64 emulate(i64 n, const i64 *a, System *t) {
    State *state = t->state;
    u8 s[2200] __attribute__((aligned(8)));
    i32 fd = (i32)a[0];
    n = (i32)n;
    if (state->is_library && __atomic_load_n(&state->is_done, __ATOMIC_ACQUIRE)) t->pthread_exit(0);
    switch (n) {
    case 0: return read_file(t, fd, (u8 *)a[1], (u64)a[2]);
    case 1: return write_file(t, fd, (const u8 *)a[1], (u64)a[2]);
    case 2: return open_file(t, HERE, (const char *)a[0], (u32)a[1], a[2]);
    case 257: return open_file(t, a[0], (const char *)a[1], (u32)a[2], a[3]);
    case 3: return close_file(t, fd);
    case 4: case 6: {
        i64 r = stat_at(t, HERE, (const char *)a[0], n == 6 ? 0x100 : 0, s);
        if (r >= 0) give_stat(s, (u8 *)a[1]);
        return r;
    }
    case 5: {
        i64 r = TRY(t->fstat(fd, s));
        if (r >= 0) give_stat(s, (u8 *)a[1]);
        return r;
    }
    case 262: {
        i64 r = stat_at(t, a[0], (const char *)a[1], a[3], s);
        if (r >= 0) give_stat(s, (u8 *)a[2]);
        return r;
    }
    case 332: {
        i64 r = stat_at(t, a[0], (const char *)a[1], a[2], s);
        if (r >= 0) give_statx(s, (u8 *)a[4]);
        return r;
    }
    case 7: return poll_files(t, (u8 *)a[0], (u32)a[1], (i32)a[2]);
    case 271: return poll_files(t, (u8 *)a[0], (u32)a[1], in_ms((const Time *)a[2]));
    case 23: return TRY(t->select(fd, (void *)a[1], (void *)a[2], (void *)a[3], (void *)a[4]));
    case 270: {
        const Time *for_ = (const Time *)a[4];
        i64 own[2];
        if (for_) { own[0] = for_->s; own[1] = (for_->ns + 999) / 1000; if (own[1] >= 1000000) own[0]++, own[1] -= 1000000; }
        return TRY(t->select(fd, (void *)a[1], (void *)a[2], (void *)a[3], for_ ? own : 0));
    }
    case 8:
        if ((u32)a[2] == 3 || (u32)a[2] == 4) return TRY(t->lseek(fd, a[1], (i32)a[2] == 3 ? 4 : 3));    /* SEEK_DATA, SEEK_HOLE */
        return TRY(t->lseek(fd, a[1], (i32)a[2]));
    case 9: return map(t, a);
    case 11: return a[1] <= 0 ? -EINVAL : TRY(t->munmap((void *)a[0], (u64)a[1]));
    case 25: return -ENOMEM;                                    /* mremap: the heap copies instead */
    case 28: return 0;                                          /* madvise: only the runtime asks, just before munmap */
    case 13: t->signal(13, (void *)1); return 0;                /* only to ignore SIGPIPE */
    case 14: {                                                  /* the start asks with an invalid operation */
        if ((u32)a[0] > 2) return *(volatile u8 *)a[1] ? -EINVAL : -EINVAL;
        u32 set = 0;
        if (!a[1]) return 0;
        for (i32 i = 1; i < 32; i++) if (rd64((u8 *)a[1]) >> (i - 1) & 1 && signal_to(i)) set |= 1u << (signal_to(i) - 1);
        return -(i64)t->pthread_sigmask((i32)a[0] + 1, &set, 0);
    }
    case 16: {
        switch ((u32)a[1]) {
        case 0x5401: return terminal(t, fd, (u8 *)a[2]);
        case 0x5413: return TRY(t->ioctl(fd, 0x40087468, 0, 0, 0, 0, 0, 0, (void *)a[2]));
        case 0x541b: return TRY(t->ioctl(fd, 0x4004667f, 0, 0, 0, 0, 0, 0, (void *)a[2]));
        case 0x5411: { u32 size = 4; return TRY(t->getsockopt(fd, 0xffff, 0x1024, (void *)a[2], &size)); }      /* SO_NWRITE */
        case 0x5421: {
            i64 f = control_file(t, fd, 3, 0);
            return f < 0 ? f : control_file(t, fd, 4, *(i32 *)a[2] ? f | 0x800 : f & ~0x800);
        }
        case 0x40049409: return -EOPNOTSUPP;                    /* FICLONE */
        }
        return -ENOTTY;
    }
    case 17: return TRY(t->pread(fd, (void *)a[1], (u64)a[2] > 0x7ffff000 ? 0x7ffff000 : (u64)a[2], a[3]));
    case 18: return TRY(t->pwrite(fd, (void *)a[1], (u64)a[2] > 0x7ffff000 ? 0x7ffff000 : (u64)a[2], a[3]));
    case 19: case 20: case 327: case 328: case 295: case 296: {
        int is_write = n == 20 || n == 328 || n == 296, is_here = n < 21 || ((n == 327 || n == 328) && a[3] == -1);
        if (!is_here) return vectors_at(t, fd, (const u64 *)a[1], a[2], a[3], is_write);
        if (special_at(t, fd)) {
            if (a[2] < 1) return -EINVAL;
            const u64 *one = (const u64 *)a[1];
            return is_write ? write_file(t, fd, (u8 *)one[0], one[1]) : read_file(t, fd, (u8 *)one[0], one[1]);
        }
        if (a[2] == 0) return t->fcntl(fd, 3, 0, 0, 0, 0, 0, 0, 0) < 0 ? failure(t) : 0;
        return is_write ? TRY(t->writev(fd, (void *)a[1], (i32)a[2])) : TRY(t->readv(fd, (void *)a[1], (i32)a[2]));
    }
    case 21: case 269: case 439: {
        i64 at = n == 21 ? HERE : a[0], path = n == 21 ? a[0] : a[1], mode = n == 21 ? a[1] : a[2], flags = n == 439 ? a[3] : 0;
        return TRY(t->faccessat(folder(at), (const char *)path, (i32)mode, (flags & 0x200 ? 0x10 : 0) | (flags & 0x100 ? 0x20 : 0)));
    }
    case 22: case 293: {
        i32 own[2];
        u32 flags = n == 293 ? (u32)a[1] : 0;
        if (t->pipe(own)) return failure(t);
        for (u32 i = 0; i < 2; i++) set_flags(t, own[i], !(flags & 0x800), (flags & 0x80000) != 0), ((i32 *)a[0])[i] = own[i];
        return 0;
    }
    case 24: t->sched_yield(); return 0;
    case 32: return copied(t, fd, TRY(t->dup(fd)));
    case 33: case 292: {
        if (n == 292 && fd == (i32)a[1]) return -EINVAL;
        if (fd == (i32)a[1]) return t->fcntl(fd, 1, 0, 0, 0, 0, 0, 0, 0) < 0 ? -EBADF : fd;
        if (t->fcntl(fd, 1, 0, 0, 0, 0, 0, 0, 0) < 0) return -EBADF;
        if (special_at(t, a[1])) close_file(t, (i32)a[1]);
        i64 r = copied(t, fd, TRY(t->dup2(fd, (i32)a[1])));
        if (r >= 0 && n == 292 && (a[2] & 0x80000)) t->fcntl((i32)r, 2, 0, 0, 0, 0, 0, 0, 1);
        return r;
    }
    case 35: return sleep(t, (const Time *)a[0], (Time *)a[1]);
    case 230: {
        const Time *until = (const Time *)a[2];
        if ((u64)until->ns >= 1000000000 || until->s < 0) return -EINVAL;
        if (!(a[1] & 1)) return sleep(t, until, (Time *)a[3]);
        for (;;) {
            u64 at = now(t, a[0]), end = (u64)until->s * 1000000000 + (u64)until->ns;
            if (at >= end) return 0;
            Time left = {(i64)((end - at) / 1000000000), (i64)((end - at) % 1000000000)};
            i64 r = sleep(t, &left, 0);
            if (r < 0) return r;
        }
    }
    case 39: return t->getpid();
    case 186: {
        u64 id = 0;
        t->pthread_threadid_np(0, &id);
        return (i64)(id & 0x7fffffff);
    }
    case 110: return t->getppid();
    case 111: return TRY(t->getpgid(0));
    case 121: return TRY(t->getpgid(fd));
    case 124: return TRY(t->getsid(fd));
    case 112: return TRY(t->setsid());
    case 102: return t->getuid();
    case 104: return t->getgid();
    case 107: return t->geteuid();
    case 108: return t->getegid();
    case 118: case 120: {
        u32 real = n == 118 ? t->getuid() : t->getgid(), now_ = n == 118 ? t->geteuid() : t->getegid();
        *(u32 *)a[0] = real; *(u32 *)a[1] = now_; *(u32 *)a[2] = now_;
        return 0;
    }
    case 115: return TRY(t->getgroups(fd, (u32 *)a[1]));
    case 140: {
        *t->__error() = 0;
        i32 r = t->getpriority(fd, (u32)a[1]);
        return r == -1 && *t->__error() ? failure(t) : 20 - r;
    }
    case 141: return TRY(t->setpriority(fd, (u32)a[1], (i32)a[2]));
    case 40: case 326: {
        if (n == 40) {
            i64 where = a[2] ? *(i64 *)a[2] : 0;
            i64 r = move_bytes(t, (i32)a[1], a[2] ? &where : 0, fd, 0, (u64)a[3]);
            if (a[2] && r >= 0) *(i64 *)a[2] = where;
            return r;
        }
        i64 from = a[1] ? *(i64 *)a[1] : 0, to = a[3] ? *(i64 *)a[3] : 0;
        if (a[5]) return -EINVAL;
        i64 r = move_bytes(t, fd, a[1] ? &from : 0, (i32)a[2], a[3] ? &to : 0, (u64)a[4]);
        if (r >= 0 && a[1]) *(i64 *)a[1] = from;
        if (r >= 0 && a[3]) *(i64 *)a[3] = to;
        return r;
    }
    case 41: {
        i32 family = fd == 10 ? 30 : fd;
        if (family != 1 && family != 2 && family != 30) return -EAFNOSUPPORT;
        return made_socket(t, TRY(t->socket(family, (i32)a[1] & 15, (i32)a[2])), (u32)a[1]);
    }
    case 53: {
        i32 own[2];
        if (t->socketpair(fd == 10 ? 30 : fd, (i32)a[1] & 15, (i32)a[2], own)) return failure(t);
        for (u32 i = 0; i < 2; i++) made_socket(t, own[i], (u32)a[1]), ((i32 *)a[3])[i] = own[i];
        return 0;
    }
    case 42: case 49: {
        i64 size = address_to((const u8 *)a[1], (u32)a[2], s);
        if (size < 0) return size;
        return n == 42 ? TRY(t->connect(fd, s, (u32)size)) : TRY(t->bind(fd, s, (u32)size));
    }
    case 43: case 288: {
        u32 size = MOST_ADDRESS, flags = n == 288 ? (u32)a[3] : 0;
        i64 r = made_socket(t, TRY(t->accept(fd, s, &size)), flags);
        if (r >= 0) address_from(s, size, (u8 *)a[1], (u32 *)a[2]);
        return r;
    }
    case 44: {
        i64 size = address_to((const u8 *)a[4], (u32)a[5], s);
        if (size < 0) return size;
        return TRY(t->sendto(fd, (void *)a[1], (u64)a[2], (i32)message_flags((u32)a[3]), size ? s : 0, (u32)size));
    }
    case 45: {
        u32 size = MOST_ADDRESS;
        i64 r = TRY(t->recvfrom(fd, (void *)a[1], (u64)a[2], (i32)message_flags((u32)a[3]), a[4] ? s : 0, a[4] ? &size : 0));
        if (r >= 0 && a[4]) address_from(s, size, (u8 *)a[4], (u32 *)a[5]);
        return r;
    }
    case 46: return send_message(t, fd, (const u8 *)a[1], (u32)a[2]);
    case 47: return receive_message(t, fd, (u8 *)a[1], (u32)a[2]);
    case 48: return TRY(t->shutdown(fd, (i32)a[1]));
    case 50: return TRY(t->listen(fd, (i32)a[1]));
    case 51: case 52: {
        u32 size = MOST_ADDRESS;
        i64 r = n == 51 ? TRY(t->getsockname(fd, s, &size)) : TRY(t->getpeername(fd, s, &size));
        if (r >= 0) address_from(s, size, (u8 *)a[1], (u32 *)a[2]);
        return r;
    }
    case 54: return set_option(t, a);
    case 55: return get_option(t, a);
    case 60: t->pthread_exit(0); return 0;
    case 231: end_all(t, fd); return 0;
    case 63: return names_of_system(t, (u8 *)a[0]);
    case 72: return control_file(t, fd, (i32)a[1], a[2]);
    case 73: return TRY(t->flock(fd, (i32)a[1]));
    case 74: case 75: case 277: return flush(t, fd);
    case 162: case 306: t->sync(); return 0;
    case 187: case 221: return t->fcntl(fd, 1, 0, 0, 0, 0, 0, 0, 0) < 0 ? -EBADF : 0;
    case 76: return TRY(t->truncate((const char *)a[0], a[1]));
    case 77: return TRY(t->ftruncate(fd, a[1]));
    case 285: {                                                 /* fallocate: only to make a file longer */
        if (a[2] < 0 || a[3] <= 0) return -EINVAL;
        if (a[1] & ~1l) return -EOPNOTSUPP;
        if (t->fstat(fd, s)) return failure(t);
        if (!(a[1] & 1) && (i64)rd64(s + 96) < a[2] + a[3]) return TRY(t->ftruncate(fd, a[2] + a[3]));
        return 0;
    }
    case 217: return entries(t, fd, (u8 *)a[1], (u64)a[2]);
    case 79: {
        char own[1100];
        if (!t->getcwd(own, sizeof own)) return failure(t);
        u64 size = length(own) + 1;
        if (size > (u64)a[1]) return -ERANGE;
        copy((u8 *)a[0], (u8 *)own, size);
        return (i64)size;
    }
    case 80: return TRY(t->chdir((const char *)a[0]));
    case 81: return TRY(t->fchdir(fd));
    case 82: return rename_at(t, HERE, (const char *)a[0], HERE, (const char *)a[1], 0);
    case 264: case 316: return rename_at(t, a[0], (const char *)a[1], a[2], (const char *)a[3], n == 316 ? (u32)a[4] : 0);
    case 83: return TRY(t->mkdirat(-2, (const char *)a[0], (u32)a[1] & 07777));
    case 258: return TRY(t->mkdirat(folder(a[0]), (const char *)a[1], (u32)a[2] & 07777));
    case 84: return remove(t, HERE, (const char *)a[0], 0x200);
    case 87: return remove(t, HERE, (const char *)a[0], 0);
    case 263: return remove(t, a[0], (const char *)a[1], a[2]);
    case 86: return TRY(t->linkat(-2, (const char *)a[0], -2, (const char *)a[1], 0));
    case 265: return TRY(t->linkat(folder(a[0]), (const char *)a[1], folder(a[2]), (const char *)a[3], a[4] & 0x400 ? 0x40 : 0));
    case 88: return TRY(t->symlinkat((const char *)a[0], -2, (const char *)a[1]));
    case 266: return TRY(t->symlinkat((const char *)a[0], folder(a[1]), (const char *)a[2]));
    case 89: return read_link(t, HERE, (const char *)a[0], (char *)a[1], a[2]);
    case 267: return read_link(t, a[0], (const char *)a[1], (char *)a[2], a[3]);
    case 133: case 259: {                                       /* mknod: a pipe or a file */
        i64 at = n == 133 ? HERE : a[0], path = n == 133 ? a[0] : a[1];
        u32 mode = (u32)(n == 133 ? a[1] : a[2]);
        if ((mode & 0170000) == 0010000 && (i32)at == HERE) return TRY(t->mkfifo((const char *)path, mode & 07777));
        if ((mode & 0170000) != 0100000 && (mode & 0170000)) return -EPERM;
        i64 f = TRY(t->openat(folder(at), (const char *)path, 0xa01, 0, 0, 0, 0, 0, mode & 07777));
        if (f >= 0) t->close((i32)f);
        return f < 0 ? f : 0;
    }
    case 90: return TRY(t->fchmodat(-2, (const char *)a[0], (u32)a[1] & 07777, 0));
    case 91: return TRY(t->fchmod(fd, (u32)a[1] & 07777));
    case 268: case 452: return TRY(t->fchmodat(folder(a[0]), (const char *)a[1], (u32)a[2] & 07777, n == 452 && (a[3] & 0x100) ? 0x20 : 0));
    case 92: case 94: return TRY(t->fchownat(-2, (const char *)a[0], (u32)a[1], (u32)a[2], n == 94 ? 0x20 : 0));
    case 93: return TRY(t->fchown(fd, (u32)a[1], (u32)a[2]));
    case 260:
        if ((a[4] & 0x1000) && !*(const char *)a[1]) return TRY(t->fchown(fd, (u32)a[2], (u32)a[3]));
        return TRY(t->fchownat(folder(a[0]), (const char *)a[1], (u32)a[2], (u32)a[3], a[4] & 0x100 ? 0x20 : 0));
    case 95: return t->umask((u32)a[0] & 0777);
    case 280: return set_times(t, a[0], (const char *)a[1], (const Time *)a[2], a[3]);
    case 235: case 132: {                                       /* utimes, in microseconds; utime, in seconds */
        Time own[2];
        const i64 *given = (const i64 *)a[1];
        if (given) for (u32 i = 0; i < 2; i++) own[i] = n == 235 ? (Time){given[2 * i], given[2 * i + 1] * 1000} : (Time){given[i], 0};
        return set_times(t, HERE, (const char *)a[0], given ? own : 0, 0);
    }
    case 137: case 138: {
        i64 r = n == 137 ? TRY(t->statfs((const char *)a[0], s)) : TRY(t->fstatfs(fd, s));
        if (r >= 0) statfs_from(s, (u8 *)a[1]);
        return r;
    }
    case 188: case 189: return TRY(t->setxattr((const char *)a[0], (const char *)a[1], (void *)a[2], (u64)a[3], 0, (i32)((a[4] & 3) << 1) | (n == 189)));
    case 190: return TRY(t->fsetxattr(fd, (const char *)a[1], (void *)a[2], (u64)a[3], 0, (i32)((a[4] & 3) << 1)));
    case 191: case 192: return TRY(t->getxattr((const char *)a[0], (const char *)a[1], a[3] ? (void *)a[2] : 0, (u64)a[3], 0, n == 192));
    case 193: return TRY(t->fgetxattr(fd, (const char *)a[1], a[3] ? (void *)a[2] : 0, (u64)a[3], 0, 0));
    case 194: case 195: return TRY(t->listxattr((const char *)a[0], a[2] ? (char *)a[1] : 0, (u64)a[2], n == 195));
    case 196: return TRY(t->flistxattr(fd, a[2] ? (char *)a[1] : 0, (u64)a[2], 0));
    case 197: case 198: return TRY(t->removexattr((const char *)a[0], (const char *)a[1], n == 198));
    case 199: return TRY(t->fremovexattr(fd, (const char *)a[1], 0));
    case 96: {
        Time it;
        if (!a[0]) return 0;
        t->clock_gettime(0, &it);
        ((i64 *)a[0])[0] = it.s;
        ((i64 *)a[0])[1] = it.ns / 1000;
        return 0;
    }
    case 201: {
        i64 it = (i64)(now(t, 0) / 1000000000);
        if (a[0]) *(i64 *)a[0] = it;
        return it;
    }
    case 228: return clock_of(a[0]) == 99 ? -EINVAL : TRY(t->clock_gettime(clock_of(a[0]), (Time *)a[1]));
    case 229: return clock_of(a[0]) == 99 ? -EINVAL : TRY(t->clock_getres(clock_of(a[0]), a[1] ? (Time *)a[1] : (Time *)s));
    case 97: return limit(t, (u32)a[0], 0, (u64 *)a[1]);
    case 302: return fd && fd != t->getpid() ? -EPERM : limit(t, (u32)a[1], (const u64 *)a[2], (u64 *)a[3]);
    case 98: {
        zero(s, 144);
        if (t->getrusage(fd == 1 ? 0 : fd, s)) return failure(t);
        wr64(s + 8, rd32(s + 8));
        wr64(s + 24, rd32(s + 24));
        wr64(s + 32, rd64(s + 32) / 1024);
        copy((u8 *)a[1], s, 144);
        return 0;
    }
    case 100: {
        if (a[0]) {
            for (i32 who = 0; who < 2; who++) {
                zero(s, 144);
                t->getrusage(-who, s);
                for (u32 i = 0; i < 2; i++) ((i64 *)a[0])[2 * who + i] = (i64)(rd64(s + 16 * i) * 100 + rd32(s + 16 * i + 8) / 10000);
            }
        }
        return (i64)(now(t, 1) / 10000000);
    }
    case 99: {
        zero((u8 *)a[0], 112);
        wr64((u8 *)a[0], now(t, 7) / 1000000000);
        wr64((u8 *)a[0] + 32, (u64)number_of(t, "hw.memsize"));
        wr64((u8 *)a[0] + 40, (u64)number_of(t, "vm.page_free_count") * PAGE);
        wr32((u8 *)a[0] + 104, 1);
        return 0;
    }
    case 204: {
        i64 count = t->sysconf(58);
        if ((u64)a[1] < 8 || a[1] & 7) return -EINVAL;
        zero((u8 *)a[2], (u64)a[1] < 128 ? (u64)a[1] : 128);
        for (i64 i = 0; i < count && i < 64; i++) *(u64 *)a[2] |= 1ul << i;
        return 8;
    }
    case 309:
        if (a[0]) *(u32 *)a[0] = 0;
        if (a[1]) *(u32 *)a[1] = 0;
        return 0;
    case 145: return 0;
    case 146: return fd == 1 || fd == 2 ? 99 : fd == 0 || fd == 3 || fd == 5 || fd == 6 ? 0 : -EINVAL;
    case 147: return fd == 1 || fd == 2 ? 1 : fd == 0 || fd == 3 || fd == 5 || fd == 6 ? 0 : -EINVAL;
    case 157: {
        if (fd == 3) return 1;
        if (fd == 4) return a[1] == 1 ? 0 : -EINVAL;
        if (fd == 38) return 0;
        if (fd == 39) return 0;
        if (fd == 15) {
            u32 k = 0;
            for (; k < 15 && ((char *)a[1])[k]; k++) s[k] = ((u8 *)a[1])[k];
            s[k] = 0;
            t->pthread_setname_np((char *)s);
            return 0;
        }
        if (fd == 16) {
            zero(s, 64);
            t->pthread_getname_np(t->pthread_self(), (char *)s, 64);
            s[15] = 0;
            copy((u8 *)a[1], s, 16);
            return 0;
        }
        return -EINVAL;
    }
    case 202: {
        u32 what = (u32)a[1] & 0x7f;
        if (what == 0) return wait_word(t, (u32 *)a[0], (u32)a[2], (const Time *)a[3]);
        if (what == 1) return wake_word(t, (u32 *)a[0], (u32)a[2]);
        return -ENOSYS;
    }
    case 318: t->arc4random_buf((void *)a[0], (u64)a[1]); return a[1];
    case 319: return temporary_file(t);
    case 436: {                                                 /* close_range, to be closed on exec */
        u32 last = (u32)a[1] < MOST_FILES ? (u32)a[1] : MOST_FILES - 1;
        if ((u32)a[0] > (u32)a[1]) return -EINVAL;
        for (u32 i = (u32)a[0]; i <= last; i++) if (a[2] & 4) t->fcntl((i32)i, 2, 0, 0, 0, 0, 0, 0, 1); else close_file(t, (i32)i);
        return 0;
    }
    case 213: return epoll_make(t, 0);
    case 291: return epoll_make(t, (u32)a[0]);
    case 233: return epoll_change(t, fd, (i32)a[1], a[2], (const u8 *)a[3]);
    case 232: case 281: {
        Time own = {(i32)a[3] / 1000, (i64)((i32)a[3] % 1000) * 1000000};
        return epoll_wait(t, fd, (u8 *)a[1], (i32)a[2], (i32)a[3] < 0 ? 0 : &own);
    }
    case 441: return epoll_wait(t, fd, (u8 *)a[1], (i32)a[2], (const Time *)a[3]);
    case 284: case 290: {
        u32 flags = n == 290 ? (u32)a[1] : 0;
        i64 r = make_special(t, EVENT, flags);
        if (r < 0) return r;
        Special *it = special_at(t, r);
        it->is_semaphore = flags & 1;
        if ((u32)a[0]) {
            u64 first = (u32)a[0];
            event_write(t, (i32)r, it, (const u8 *)&first, 8);
        }
        return r;
    }
    case 283: {
        if (clock_of(a[0]) == 99) return -EINVAL;
        i64 r = make_special(t, TIMER, (u32)a[1]);
        if (r >= 0) special_at(t, r)->is_semaphore = (u32)a[0];
        return r;
    }
    case 286: case 287: {
        Special *it = special_at(t, fd);
        if (!it || it->kind != TIMER) return t->fcntl(fd, 1, 0, 0, 0, 0, 0, 0, 0) < 0 ? -EBADF : -EINVAL;
        if (n == 286) return timer_set(t, fd, it, a[1], (const u64 *)a[2], (u64 *)a[3]);
        take(t, &it->lock);
        timer_get(t, it, (u64 *)a[1]);
        give(&it->lock);
        return 0;
    }
    case 289: return signals_make(t, fd, rd64((const u8 *)a[1]), (u32)a[3]);
    case 161: case 170: case 171: case 164: case 227: return -EPERM;
    case 303: return -EOPNOTSUPP;
    }
    return -ENOSYS;
}

/* The compiler may call these for a structure's copy. */
__attribute__((used)) void *memset(void *p, int c, u64 n) { u8 *b = p; while (n--) *b++ = (u8)c; return p; }
__attribute__((used)) void *memcpy(void *d, const void *s, u64 n) { u8 *x = d; const u8 *y = s; while (n--) *x++ = *y++; return d; }
