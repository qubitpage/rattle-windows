/* Rattle Windows runtime: the Linux system calls that std makes, on top of Win32.
 *
 * Compiled with mingw-w64 into position-independent machine code that follows dispatch.S in the
 * same routine (see build.sh). It has no relocations, no C library and no writable static data:
 * its state is one block that it allocates on the first call and keeps in the runtime's cell.
 *
 * Linux descriptors are indexes into a table of Windows handles. Paths are UTF-8 with '/'; an
 * absolute Linux path "/c/x/y" means "C:\x\y", and "C:/x" or "C:\x" are taken as they are. Paths
 * that Windows gives back (getcwd) are given in the "/c/x" form, so std sees absolute paths. */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef long long i64;
typedef int i32;
typedef u16 wchar;
typedef void *HANDLE;

#define API __attribute__((ms_abi))
#define NOINLINE __attribute__((noinline))

/* ------------------------------------------------------------------ the import table */
/* Offsets come from imports.py through iat.h, as slot numbers. */
#include "iat.h"
#define CALL(type, name) ((type)(iat[SLOT_##name]))

typedef void *(API *fn_VirtualAlloc)(void *, u64, u32, u32);
typedef i32 (API *fn_VirtualFree)(void *, u64, u32);
typedef HANDLE (API *fn_CreateFileW)(const wchar *, u32, u32, void *, u32, u32, HANDLE);
typedef i32 (API *fn_CloseHandle)(HANDLE);
typedef i32 (API *fn_ReadFile)(HANDLE, void *, u32, u32 *, void *);
typedef i32 (API *fn_WriteFile)(HANDLE, const void *, u32, u32 *, void *);
typedef i32 (API *fn_SetFilePointerEx)(HANDLE, i64, i64 *, u32);
typedef i32 (API *fn_SetEndOfFile)(HANDLE);
typedef i32 (API *fn_FlushFileBuffers)(HANDLE);
typedef u32 (API *fn_GetFileType)(HANDLE);
typedef u32 (API *fn_GetFileAttributesW)(const wchar *);
typedef i32 (API *fn_CreateDirectoryW)(const wchar *, void *);
typedef i32 (API *fn_RemoveDirectoryW)(const wchar *);
typedef i32 (API *fn_DeleteFileW)(const wchar *);
typedef i32 (API *fn_MoveFileExW)(const wchar *, const wchar *, u32);
typedef u32 (API *fn_GetCurrentDirectoryW)(u32, wchar *);
typedef i32 (API *fn_SetCurrentDirectoryW)(const wchar *);
typedef i32 (API *fn_MultiByteToWideChar)(u32, u32, const char *, i32, wchar *, i32);
typedef i32 (API *fn_WideCharToMultiByte)(u32, u32, const wchar *, i32, char *, i32, const char *, i32 *);
typedef u32 (API *fn_GetLastError)(void);
typedef i32 (API *fn_DuplicateHandle)(HANDLE, HANDLE, HANDLE, HANDLE *, u32, i32, u32);
typedef HANDLE (API *fn_GetCurrentProcess)(void);
typedef i32 (API *fn_CreatePipe)(HANDLE *, HANDLE *, void *, u32);
typedef u32 (API *fn_GetCurrentProcessId)(void);
typedef u32 (API *fn_GetCurrentThreadId)(void);
typedef i32 (API *fn_GetConsoleMode)(HANDLE, u32 *);
typedef u32 (API *fn_GetActiveProcessorCount)(u16);
typedef void (API *fn_SRWLock)(void *);
typedef HANDLE (API *fn_GetStdHandle)(u32);
typedef i32 (API *fn_GetFileInformationByHandle)(HANDLE, void *);
typedef i32 (API *fn_GetFileInformationByHandleEx)(HANDLE, i32, void *, u32);
typedef i32 (API *fn_SetConsoleCP)(u32);
typedef i32 (API *fn_GetComputerNameA)(char *, u32 *);
typedef HANDLE (API *fn_LoadLibraryA)(const char *);
typedef void *(API *fn_GetProcAddress)(HANDLE, const char *);
typedef i32 (API *fn_VirtualProtect)(void *, u64, u32, u32 *);
typedef i64 (API *fn_DefWindowProcW)(HANDLE, u32, u64, i64);
typedef void (API *fn_PostQuitMessage)(i32);
typedef u64 (API *fn_any)(u64, u64, u64, u64, u64, u64, u64, u64, u64, u64, u64, u64, u64, u64, u64, u64);

/* ------------------------------------------------------------------ errors */
enum {
    EPERM = 1, ENOENT = 2, EINTR = 4, EIO = 5, EBADF = 9, EAGAIN = 11, ENOMEM = 12, EACCES = 13,
    EBUSY = 16, EEXIST = 17, EXDEV = 18, ENOTDIR = 20, EISDIR = 21, EINVAL = 22, EMFILE = 24,
    ENOTTY = 25, ENOSPC = 28, ESPIPE = 29, EPIPE = 32, ERANGE = 34, ENAMETOOLONG = 36, ENOSYS = 38,
    ENOTEMPTY = 39,
};

static i64 errno_of(u32 e) {
    switch (e) {
    case 2: case 3: case 15: case 161: case 123: return -ENOENT;   /* file, path, drive, bad name */
    case 5: case 19: return -EACCES;
    case 6: return -EBADF;
    case 8: case 14: return -ENOMEM;
    case 17: return -EXDEV;
    case 32: case 33: return -EBUSY;
    case 39: case 112: return -ENOSPC;
    case 80: case 183: return -EEXIST;
    case 87: return -EINVAL;
    case 109: case 232: return -EPIPE;
    case 145: return -ENOTEMPTY;
    case 206: return -ENAMETOOLONG;
    case 267: return -ENOTDIR;
    default: return -EIO;
    }
}

/* ------------------------------------------------------------------ state */
#define MAX_FDS 4096
#define DIR_BUFFER 65536
#define PATH_UNITS 32768

enum { K_FREE = 0, K_FILE, K_DIR, K_CONSOLE, K_PIPE, K_NULL, K_SOCKET, K_MEMORY };

#define NET_FUNCTIONS 21

struct fd {
    HANDLE handle;
    u32 kind;
    u32 flags;          /* Linux open flags */
    u8 *dir;            /* a directory's listing buffer or the bytes of a K_MEMORY file, VirtualAlloc'd */
    u32 dir_used, dir_at;
    u32 dir_done;
    u32 datagrams;      /* a socket of datagrams */
};

#define EVENTS 1024

struct event { u64 window, message, wparam, lparam; };

struct state {
    void *lock;                     /* SRWLOCK */
    void **iat;
    void *events_lock;              /* SRWLOCK, for the window procedure's queue */
    u32 events_head, events_count;
    struct event events[EVENTS];
    u8 *procedure;                  /* the window procedure's thunk */
    HANDLE user32;
    void *procedure_default, *procedure_quit;
    u32 keeps_open;                 /* WM_CLOSE is left to the program */
    u32 typed_at, typed_end;        /* what was read from the console and not yet given, in `typed` */
    u8 typed[4096];
    void *net[NET_FUNCTIONS];       /* Winsock's functions, in the order of the N_ enum */
    struct fd fds[MAX_FDS];
    wchar path_a[PATH_UNITS];       /* scratch for one path, under the lock */
    wchar path_b[PATH_UNITS];
};

#define O_ACCMODE 3
#define O_WRONLY 1
#define O_RDWR 2
#define O_CREAT 0x40
#define O_EXCL 0x80
#define O_TRUNC 0x200
#define O_APPEND 0x400
#define O_DIRECTORY 0x10000
#define O_PATH 0x200000
#define AT_FDCWD (-100)
#define AT_REMOVEDIR 0x200
#define AT_EMPTY_PATH 0x1000

static void *zero(void *p, u64 n) { u8 *b = p; while (n--) *b++ = 0; return p; }

/* gcc may call these for struct copies even when freestanding. */
__attribute__((used)) void *memset(void *p, int c, u64 n) { u8 *b = p; while (n--) *b++ = (u8)c; return p; }
__attribute__((used)) void *memcpy(void *d, const void *s, u64 n) { u8 *a = d; const u8 *b = s; while (n--) *a++ = *b++; return d; }

static struct state *init(void **iat, u64 *cell) {
    struct state *st = CALL(fn_VirtualAlloc, VirtualAlloc)(0, sizeof(struct state), 0x3000, 4);
    if (!st) return 0;
    for (u32 i = 0; i < 3; i++) {
        HANDLE h = CALL(fn_GetStdHandle, GetStdHandle)((u32)(-10 - (i32)i));
        st->fds[i].handle = h;
        u32 type = h ? CALL(fn_GetFileType, GetFileType)(h) : 0;
        /* A program with windows has no standard streams: like /dev/null then. */
        st->fds[i].kind = !h || h == (HANDLE)(i64)-1 ? K_NULL : type == 2 ? K_CONSOLE : type == 3 ? K_PIPE : K_FILE;
        st->fds[i].flags = i == 0 ? 0 : O_WRONLY;
    }
    CALL(fn_SetConsoleCP, SetConsoleOutputCP)(65001);   /* UTF-8 on the console */
    CALL(fn_SetConsoleCP, SetConsoleCP)(65001);
    st->iat = iat;
    /* Two threads may both make the program's first call here: the one that comes second takes the other's. */
    u64 first = __sync_val_compare_and_swap(&cell[0], 0, (u64)st);
    if (first) { CALL(fn_VirtualFree, VirtualFree)(st, 0, 0x8000); return (struct state *)first; }
    return st;
}

/* A descriptor is a 32-bit argument, whose register's upper half says nothing. */
static struct fd *fd_of(struct state *st, i64 fd) {
    fd = (i32)fd;
    if (fd < 0 || fd >= MAX_FDS || st->fds[fd].kind == K_FREE) return 0;
    return &st->fds[fd];
}

static i64 new_fd(struct state *st, HANDLE h, u32 kind, u32 flags) {
    for (i64 i = 0; i < MAX_FDS; i++) {
        if (st->fds[i].kind == K_FREE) {
            zero(&st->fds[i], sizeof(struct fd));
            st->fds[i].handle = h;
            st->fds[i].kind = kind;
            st->fds[i].flags = flags;
            return i;
        }
    }
    return -EMFILE;
}

/* ------------------------------------------------------------------ paths */
static u64 cstrlen(const char *s) { u64 n = 0; while (s[n]) n++; return n; }

/* Converts a Linux path to a Windows one in `out` (PATH_UNITS units). `base` is the directory that
 * a relative path is in, or 0 for the current directory. Returns the length, or a negative errno. */
static i64 win_path(void **iat, const char *path, const wchar *base, wchar *out) {
    u64 n = cstrlen(path);
    if (n == 0) return -ENOENT;
    if (n >= PATH_UNITS / 2) return -ENAMETOOLONG;
    u64 at = 0;
    const char *p = path;
    /* std takes a path apart at '/' alone. So a program that refuses ".." in a name that it was given wouldn't see one next
       to a '\\', which Windows takes for a separator too. Nor would it see a colon, which on Windows names a hidden stream of
       a file. Neither gets through here. */
    for (u64 i = 0; i < n; i++) {
        if (p[i] == ':' && !(i == 1 && ((p[0] | 0x20) >= 'a' && (p[0] | 0x20) <= 'z'))) return -EINVAL;
        if (p[i] == '.' && p[i + 1] == '.') {
            int starts = i == 0 || p[i - 1] == '/' || p[i - 1] == '\\', ends = p[i + 2] == 0 || p[i + 2] == '/' || p[i + 2] == '\\';
            if (starts && ends && ((i && p[i - 1] == '\\') || p[i + 2] == '\\')) return -EINVAL;
        }
    }
    if (p[0] == '/') {
        /* On Linux "//x" is "/x", and on Windows another computer's share. */
        while (p[1] == '/' || p[1] == '\\') p++;
        /* "/c" or "/c/..." is drive C. "/" alone, or "/x/..." with a longer first part, is the
           current drive's root. */
        if (((p[1] >= 'a' && p[1] <= 'z') || (p[1] >= 'A' && p[1] <= 'Z')) && (p[2] == '/' || p[2] == 0)) {
            out[at++] = (wchar)(p[1] & ~0x20);
            out[at++] = ':';
            out[at++] = '\\';
            p += p[2] ? 3 : 2;
        } else {
            out[at++] = '\\';
            p += 1;
        }
    } else if (base && !(p[1] == ':' && ((p[0] | 0x20) >= 'a' && (p[0] | 0x20) <= 'z'))) {
        while (*base && at < PATH_UNITS / 2) out[at++] = *base++;
        if (*base) return -ENAMETOOLONG;
        if (at && out[at - 1] != '\\') out[at++] = '\\';
    }
    i32 m = CALL(fn_MultiByteToWideChar, MultiByteToWideChar)(65001, 8, p, -1, out + at, (i32)(PATH_UNITS - at));
    if (m <= 0) return -EINVAL;
    at += (u64)m - 1;
    for (u64 i = 0; i < at; i++) if (out[i] == '/') out[i] = '\\';
    /* A path that ends with a separator (except a root) loses it. */
    while (at > 3 && out[at - 1] == '\\') out[--at] = 0;
    return (i64)at;
}

/* The directory of `dirfd`, as a Windows path, or 0 for the current directory. */
static const wchar *dir_base(struct state *st, i64 dirfd, i64 *error) {
    *error = 0;
    dirfd = (i32)dirfd;
    if (dirfd == AT_FDCWD) return 0;
    struct fd *f = fd_of(st, dirfd);
    if (!f) { *error = -EBADF; return 0; }
    if (f->kind != K_DIR || !f->dir) { *error = -ENOTDIR; return 0; }
    return (const wchar *)(f->dir + DIR_BUFFER);   /* the path is kept after the listing buffer */
}

/* Windows path -> "/c/x" form, UTF-8, into buf. Returns length without the null or -ERANGE. */
static i64 linux_path(void **iat, const wchar *w, char *buf, u64 size) {
    u64 at = 0;
    if (w[0] && w[1] == ':') {
        if (size < 4) return -ERANGE;
        buf[at++] = '/';
        buf[at++] = (char)(w[0] | 0x20);
        w += 2;
    }
    i32 n = CALL(fn_WideCharToMultiByte, WideCharToMultiByte)(65001, 0, w, -1, buf + at, (i32)(size - at), 0, 0);
    if (n <= 0) return -ERANGE;
    at += (u64)n - 1;
    for (u64 i = 0; i < at; i++) if (buf[i] == '\\') buf[i] = '/';
    if (at > 2 && buf[at - 1] == '/') buf[--at] = 0;
    if (at == 2 && buf[0] == '/') { buf[at++] = '/'; buf[at] = 0; }
    return (i64)at;
}

/* ------------------------------------------------------------------ files */
#define GENERIC_READ 0x80000000u
#define GENERIC_WRITE 0x40000000u
#define FILE_READ_ATTRIBUTES 0x80u
#define FILE_SHARE_ALL 7u
#define FILE_FLAG_BACKUP_SEMANTICS 0x02000000u
#define FILE_ATTRIBUTE_DIRECTORY 0x10u
#define FILE_ATTRIBUTE_READONLY 0x1u
#define INVALID_HANDLE ((HANDLE)(i64)-1)

#define FILE_FLAG_OPEN_REPARSE_POINT 0x00200000u
#define FILE_ATTRIBUTE_REPARSE_POINT 0x400u
#define O_NOFOLLOW 0x20000
#define ELOOP 40

/* Whether a reparse point leads to another file or folder: a symbolic link or a junction. Other kinds, such as a file that
   OneDrive hasn't fetched yet, are files like any. */
static int leads_on(u32 attributes, u32 tag) {
    return (attributes & FILE_ATTRIBUTE_REPARSE_POINT) && (tag == 0xa000000c || tag == 0xa0000003);
}

/* The same of an open file. What was opened without FILE_FLAG_OPEN_REPARSE_POINT is never one. */
static int is_link(void **iat, HANDLE h) {
    u32 info[2] = {0, 0};                                 /* FILE_ATTRIBUTE_TAG_INFO */
    return CALL(fn_GetFileInformationByHandleEx, GetFileInformationByHandleEx)(h, 9, info, 8) && leads_on(info[0], info[1]);
}

/* And of a path. */
static int is_link_at(void **iat, const wchar *path) {
    HANDLE h = CALL(fn_CreateFileW, CreateFileW)(path, FILE_READ_ATTRIBUTES, FILE_SHARE_ALL, 0, 3,
                                                 FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, 0);
    if (h == INVALID_HANDLE) return 0;
    int is = is_link(iat, h);
    CALL(fn_CloseHandle, CloseHandle)(h);
    return is;
}

static i64 do_open(void **iat, struct state *st, i64 dirfd, const char *path, u64 flags) {
    i64 error;
    const wchar *base = dir_base(st, dirfd, &error);
    if (error) return error;
    wchar *w = st->path_a;
    i64 len = win_path(iat, path, base, w);
    if (len < 0) return len;

    u32 attributes = CALL(fn_GetFileAttributesW, GetFileAttributesW)(w);
    int exists = attributes != 0xffffffffu;
    int is_dir = exists && (attributes & FILE_ATTRIBUTE_DIRECTORY);
    if ((flags & O_DIRECTORY) && exists && !is_dir) return -ENOTDIR;
    if ((flags & O_DIRECTORY) && !exists) return -ENOENT;
    if (is_dir && (flags & O_ACCMODE) != 0 && !(flags & O_PATH)) return -EISDIR;

    u32 access = 0;
    if (flags & O_PATH) access = FILE_READ_ATTRIBUTES;
    else if ((flags & O_ACCMODE) == O_WRONLY) access = GENERIC_WRITE;
    else if ((flags & O_ACCMODE) == O_RDWR) access = GENERIC_READ | GENERIC_WRITE;
    else access = GENERIC_READ;
    if (is_dir) access = GENERIC_READ;

    u32 disposition = 3;                                  /* OPEN_EXISTING */
    if ((flags & O_CREAT) && (flags & O_EXCL)) disposition = 1;   /* CREATE_NEW */
    else if ((flags & O_CREAT) && (flags & O_TRUNC)) disposition = 2;   /* CREATE_ALWAYS */
    else if (flags & O_CREAT) disposition = 4;           /* OPEN_ALWAYS */
    else if (flags & O_TRUNC) disposition = 5;           /* TRUNCATE_EXISTING */

    /* With O_NOFOLLOW the link itself is opened, and then refused, so that nothing can put a link there in between. */
    u32 how = flags & O_NOFOLLOW ? FILE_FLAG_OPEN_REPARSE_POINT : 0;
    if (how && (attributes & FILE_ATTRIBUTE_REPARSE_POINT) && exists && !is_link_at(iat, w)) how = 0;
    if (how && exists && (disposition == 2 || disposition == 5) && is_link_at(iat, w)) return -ELOOP;
    HANDLE h = CALL(fn_CreateFileW, CreateFileW)(w, access, FILE_SHARE_ALL, 0, disposition,
                                                 FILE_FLAG_BACKUP_SEMANTICS | 0x80 | how, 0);
    if (h == INVALID_HANDLE) return errno_of(CALL(fn_GetLastError, GetLastError)());
    if (how && is_link(iat, h)) { CALL(fn_CloseHandle, CloseHandle)(h); return -ELOOP; }
    /* In any folder, names such as CON and COM1 are devices, and reading one could wait forever. */
    if (!is_dir && CALL(fn_GetFileType, GetFileType)(h) == 2) { CALL(fn_CloseHandle, CloseHandle)(h); return -EACCES; }
    i64 fd = new_fd(st, h, is_dir ? K_DIR : K_FILE, (u32)flags);
    if (fd < 0) { CALL(fn_CloseHandle, CloseHandle)(h); return fd; }
    if (is_dir) {
        /* The listing buffer, then the directory's path for openat and friends. */
        u8 *d = CALL(fn_VirtualAlloc, VirtualAlloc)(0, DIR_BUFFER + PATH_UNITS * 2, 0x3000, 4);
        if (!d) { CALL(fn_CloseHandle, CloseHandle)(h); st->fds[fd].kind = K_FREE; return -ENOMEM; }
        wchar *keep = (wchar *)(d + DIR_BUFFER);
        for (i64 i = 0; i <= len; i++) keep[i] = w[i];
        st->fds[fd].dir = d;
    }
    return fd;
}

typedef i32 (API *fn_closesocket)(HANDLE);
static void close_socket(struct state *st, HANDLE s);

static i64 do_close(void **iat, struct state *st, i64 fd) {
    fd = (i32)fd;
    struct fd *f = fd_of(st, fd);
    if (!f) return -EBADF;
    if (f->kind == K_SOCKET) close_socket(st, f->handle);
    else if (fd > 2 && f->handle) CALL(fn_CloseHandle, CloseHandle)(f->handle);
    if (f->dir) CALL(fn_VirtualFree, VirtualFree)(f->dir, 0, 0x8000);
    zero(f, sizeof *f);
    return 0;
}

static i64 do_read(void **iat, struct fd *f, u8 *buf, u64 len, i64 offset) {
    if (f->kind == K_NULL) return 0;
    if (f->kind == K_DIR) return -EISDIR;
    if (offset >= 0 && f->kind != K_FILE && f->kind != K_MEMORY) return -ESPIPE;
    if (f->kind == K_MEMORY) {
        u64 at = offset >= 0 ? (u64)offset : f->dir_at;
        u64 n = at >= f->dir_used ? 0 : f->dir_used - at;
        if (n > len) n = len;
        for (u64 i = 0; i < n; i++) buf[i] = f->dir[at + i];
        if (offset < 0) f->dir_at += (u32)n;
        return (i64)n;
    }
    if (len > 0x7fffffff) len = 0x7fffffff;
    i64 saved = 0;
    if (offset >= 0) {
        if (!CALL(fn_SetFilePointerEx, SetFilePointerEx)(f->handle, 0, &saved, 1)) return -ESPIPE;
        CALL(fn_SetFilePointerEx, SetFilePointerEx)(f->handle, offset, 0, 0);
    }
    u32 got = 0;
    i32 ok = CALL(fn_ReadFile, ReadFile)(f->handle, buf, (u32)len, &got, 0);
    u32 e = ok ? 0 : CALL(fn_GetLastError, GetLastError)();
    if (offset >= 0) CALL(fn_SetFilePointerEx, SetFilePointerEx)(f->handle, saved, 0, 0);
    if (!ok) return (e == 109 || e == 38) ? 0 : errno_of(e);   /* a closed pipe or the end */
    return got;
}

typedef i32 (API *fn_ReadConsoleW)(HANDLE, wchar *, u32, u32 *, void *);

/* What is typed, as UTF-8. ReadFile gives a zero for each letter that isn't ASCII, whatever the code page. What the
   caller has no room for waits in `typed`. */
static NOINLINE i64 console_read(void **iat, struct state *st, HANDLE h, u8 *buf, u64 len) {
    if (!len) return 0;
    for (;;) {
        CALL(fn_SRWLock, AcquireSRWLockExclusive)(&st->lock);
        u64 n = st->typed_end - st->typed_at;
        if (n > len) n = len;
        for (u64 i = 0; i < n; i++) buf[i] = st->typed[st->typed_at + i];
        st->typed_at += (u32)n;
        CALL(fn_SRWLock, ReleaseSRWLockExclusive)(&st->lock);
        if (n) return (i64)n;
        fn_ReadConsoleW read = (fn_ReadConsoleW)CALL(fn_GetProcAddress, GetProcAddress)(
            CALL(fn_LoadLibraryA, LoadLibraryA)("kernel32.dll"), "ReadConsoleW");
        wchar units[1002];
        u32 got = 0, more = 0;
        if (!read(h, units, 1000, &got, 0)) return errno_of(CALL(fn_GetLastError, GetLastError)());
        if (got && units[got - 1] >= 0xd800 && units[got - 1] < 0xdc00 && read(h, units + got, 1, &more, 0)) got += more;
        if (!got || units[0] == 26) return 0;           /* Ctrl+Z at the start of a line ends the input */
        CALL(fn_SRWLock, AcquireSRWLockExclusive)(&st->lock);
        i32 bytes = CALL(fn_WideCharToMultiByte, WideCharToMultiByte)(65001, 0, units, (i32)got, (char *)st->typed, 4096, 0, 0);
        st->typed_at = 0;
        st->typed_end = bytes > 0 ? (u32)bytes : 0;
        CALL(fn_SRWLock, ReleaseSRWLockExclusive)(&st->lock);
    }
}

static i64 do_write(void **iat, struct fd *f, const u8 *buf, u64 len, i64 offset) {
    if (f->kind == K_NULL) return f->flags & O_ACCMODE ? (i64)len : -EBADF;
    if (f->kind == K_DIR) return -EISDIR;
    if (f->kind == K_MEMORY) return -EBADF;
    if (offset >= 0 && f->kind != K_FILE) return -ESPIPE;
    i64 saved = 0;
    if (offset >= 0) {
        if (!CALL(fn_SetFilePointerEx, SetFilePointerEx)(f->handle, 0, &saved, 1)) return -ESPIPE;
        CALL(fn_SetFilePointerEx, SetFilePointerEx)(f->handle, offset, 0, 0);
    } else if (f->flags & O_APPEND) {
        CALL(fn_SetFilePointerEx, SetFilePointerEx)(f->handle, 0, 0, 2);
    }
    u64 done = 0;
    i64 result = 0;
    while (done < len) {
        u32 part = len - done > 0x7fffffff ? 0x7fffffff : (u32)(len - done);
        u32 put = 0;
        if (!CALL(fn_WriteFile, WriteFile)(f->handle, buf + done, part, &put, 0)) {
            result = errno_of(CALL(fn_GetLastError, GetLastError)());
            break;
        }
        done += put;
        if (put == 0) break;
    }
    if (offset >= 0) CALL(fn_SetFilePointerEx, SetFilePointerEx)(f->handle, saved, 0, 0);
    return done ? (i64)done : result;
}

struct iovec { u8 *base; u64 len; };

/* A short writev to a pipe is one write, so that threads' lines don't mix. */
static i64 pipe_vector(void **iat, struct fd *f, struct iovec *v, i64 count);


static i64 do_vector(void **iat, struct fd *f, struct iovec *v, i64 count, i64 offset, int writing) {
    i64 total = 0;
    for (i64 i = 0; i < count; i++) {
        i64 r = writing ? do_write(iat, f, v[i].base, v[i].len, offset)
                        : do_read(iat, f, v[i].base, v[i].len, offset);
        if (r < 0) return total ? total : r;
        total += r;
        if (offset >= 0) offset += r;
        if ((u64)r < v[i].len) break;
    }
    return total;
}

/* ------------------------------------------------------------------ metadata */
struct by_handle {
    u32 attributes;
    u64 created, accessed, written;     /* FILETIME, as two u32 each; read below */
    u32 volume, size_high, size_low, links, index_high, index_low;
};

/* BY_HANDLE_FILE_INFORMATION, read by offset to avoid padding questions. */
static u32 rd32(const u8 *p) { return p[0] | p[1] << 8 | p[2] << 16 | (u32)p[3] << 24; }
static u64 rd64(const u8 *p) { return rd32(p) | (u64)rd32(p + 4) << 32; }
static void wr16(u8 *p, u32 v) { p[0] = (u8)v; p[1] = (u8)(v >> 8); }
static void wr32(u8 *p, u32 v) { wr16(p, v); wr16(p + 2, v >> 16); }
static void wr64(u8 *p, u64 v) { wr32(p, (u32)v); wr32(p + 4, (u32)(v >> 32)); }

#define UNIX_EPOCH 116444736000000000ull

struct meta { u64 dev, ino, nlink, size, atime, mtime, ctime, btime; u32 mode; };

static i64 meta_of(void **iat, struct fd *f, struct meta *m) {
    zero(m, sizeof *m);
    if (f->kind != K_FILE && f->kind != K_DIR) {
        m->mode = f->kind == K_CONSOLE || f->kind == K_NULL ? 0020620 : f->kind == K_SOCKET ? 0140777
                : f->kind == K_MEMORY ? 0100444 : 0010600;
        m->size = f->kind == K_MEMORY ? f->dir_used : 0;
        m->nlink = 1;
        return 0;
    }
    u8 info[52];
    if (!CALL(fn_GetFileInformationByHandle, GetFileInformationByHandle)(f->handle, info))
        return errno_of(CALL(fn_GetLastError, GetLastError)());
    u32 attributes = rd32(info);
    m->btime = rd64(info + 4);
    m->atime = rd64(info + 12);
    m->mtime = rd64(info + 20);
    m->ctime = m->mtime;
    m->dev = rd32(info + 28);
    m->size = (u64)rd32(info + 32) << 32 | rd32(info + 36);
    m->nlink = rd32(info + 40);
    m->ino = (u64)rd32(info + 44) << 32 | rd32(info + 48);
    if (attributes & FILE_ATTRIBUTE_DIRECTORY) m->mode = 0040755;
    else m->mode = (attributes & FILE_ATTRIBUTE_READONLY) ? 0100444 : 0100644;
    return 0;
}

static void split_time(u64 filetime, i64 *sec, u32 *nsec) {
    if (filetime < UNIX_EPOCH) { *sec = 0; *nsec = 0; return; }
    u64 t = filetime - UNIX_EPOCH;
    *sec = (i64)(t / 10000000);
    *nsec = (u32)(t % 10000000) * 100;
}

static void fill_stat(u8 *out, struct meta *m) {
    zero(out, 144);
    wr64(out + 0, m->dev);
    wr64(out + 8, m->ino);
    wr64(out + 16, m->nlink);
    wr32(out + 24, m->mode);
    wr64(out + 48, m->size);
    wr64(out + 56, 4096);
    wr64(out + 64, (m->size + 511) / 512);
    i64 s; u32 ns;
    split_time(m->atime, &s, &ns); wr64(out + 72, (u64)s); wr64(out + 80, ns);
    split_time(m->mtime, &s, &ns); wr64(out + 88, (u64)s); wr64(out + 96, ns);
    split_time(m->ctime, &s, &ns); wr64(out + 104, (u64)s); wr64(out + 112, ns);
}

static void fill_statx(u8 *out, struct meta *m) {
    zero(out, 256);
    wr32(out + 0, 0xfff);               /* STATX_BASIC_STATS | STATX_BTIME */
    wr32(out + 4, 4096);
    wr32(out + 16, (u32)m->nlink);
    wr16(out + 28, m->mode);
    wr64(out + 32, m->ino);
    wr64(out + 40, m->size);
    wr64(out + 48, (m->size + 511) / 512);
    i64 s; u32 ns;
    split_time(m->atime, &s, &ns); wr64(out + 64, (u64)s); wr32(out + 72, ns);
    split_time(m->btime, &s, &ns); wr64(out + 80, (u64)s); wr32(out + 88, ns);
    split_time(m->ctime, &s, &ns); wr64(out + 96, (u64)s); wr32(out + 104, ns);
    split_time(m->mtime, &s, &ns); wr64(out + 112, (u64)s); wr32(out + 120, ns);
    wr32(out + 136, (u32)(m->dev >> 8));
    wr32(out + 140, (u32)(m->dev & 0xff));
}

/* Metadata of a path, relative to dirfd; or of dirfd itself with an empty path. */
static i64 meta_at(void **iat, struct state *st, i64 dirfd, const char *path, u64 flags, struct meta *m) {
    if ((flags & AT_EMPTY_PATH) && path && path[0] == 0) {
        struct fd *f = fd_of(st, dirfd);
        if (!f) return -EBADF;
        return meta_of(iat, f, m);
    }
    i64 error;
    const wchar *base = dir_base(st, dirfd, &error);
    if (error) return error;
    i64 len = win_path(iat, path, base, st->path_a);
    if (len < 0) return len;
    int may_be_link = (flags & 0x100) && is_link_at(iat, st->path_a);   /* AT_SYMLINK_NOFOLLOW */
    HANDLE h = CALL(fn_CreateFileW, CreateFileW)(st->path_a, FILE_READ_ATTRIBUTES, FILE_SHARE_ALL, 0, 3,
                                                 FILE_FLAG_BACKUP_SEMANTICS | (may_be_link ? FILE_FLAG_OPEN_REPARSE_POINT : 0), 0);
    if (h == INVALID_HANDLE) return errno_of(CALL(fn_GetLastError, GetLastError)());
    struct fd tmp;
    zero(&tmp, sizeof tmp);
    tmp.handle = h;
    tmp.kind = K_FILE;
    i64 r = meta_of(iat, &tmp, m);
    if (r == 0 && may_be_link && is_link(iat, h)) m->mode = 0120777;
    CALL(fn_CloseHandle, CloseHandle)(h);
    return r;
}

typedef i32 (API *fn_SetFileInformationByHandle)(HANDLE, i32, const void *, u32);
typedef void (API *fn_GetSystemTimePreciseAsFileTime)(u64 *);

static HANDLE open_attributes(void **iat, const wchar *path) {
    return CALL(fn_CreateFileW, CreateFileW)(path, FILE_READ_ATTRIBUTES | 0x100, FILE_SHARE_ALL, 0, 3,
                                             FILE_FLAG_BACKUP_SEMANTICS, 0);
}

/* Sets a file's access and write times from Linux's two timespecs, or without them, whether it's read-only from
   `mode`. */
static i64 change_attributes(void **iat, HANDLE h, const i64 *times, u32 mode) {
    HANDLE kernel = CALL(fn_LoadLibraryA, LoadLibraryA)("kernel32.dll");
    fn_SetFileInformationByHandle set =
        (fn_SetFileInformationByHandle)CALL(fn_GetProcAddress, GetProcAddress)(kernel, "SetFileInformationByHandle");
    if (!set) return -ENOSYS;
    /* FILE_BASIC_INFO: created, accessed, written, changed, attributes; 0 leaves one as it is. */
    u64 info[5] = {0, 0, 0, 0, 0};
    if (times) {
        for (u32 i = 0; i < 2; i++) {
            i64 seconds = times[2 * i], nanos = times[2 * i + 1];
            if (nanos == 0x3ffffffe) continue;          /* UTIME_OMIT */
            if (nanos == 0x3fffffff) CALL(fn_GetSystemTimePreciseAsFileTime, GetSystemTimePreciseAsFileTime)(&info[1 + i]);
            else info[1 + i] = (u64)(seconds * 10000000 + nanos / 100) + UNIX_EPOCH;
        }
    } else {
        u8 now[52];
        if (!CALL(fn_GetFileInformationByHandle, GetFileInformationByHandle)(h, now))
            return errno_of(CALL(fn_GetLastError, GetLastError)());
        u32 attributes = rd32(now);
        if (attributes & FILE_ATTRIBUTE_DIRECTORY) return 0;
        attributes = mode & 0222 ? attributes & ~FILE_ATTRIBUTE_READONLY : attributes | FILE_ATTRIBUTE_READONLY;
        info[4] = attributes ? attributes : 0x80;       /* FILE_ATTRIBUTE_NORMAL */
    }
    return set(h, 0, info, 40) ? 0 : errno_of(CALL(fn_GetLastError, GetLastError)());
}

/* ------------------------------------------------------------------ directories */
/* getdents64 from FILE_ID_BOTH_DIR_INFO (class 10). Entries that don't fit stay for the next call. */
static i64 do_getdents(void **iat, struct fd *f, u8 *out, u64 size) {
    if (f->kind != K_DIR || !f->dir) return -ENOTDIR;
    u64 put = 0;
    for (;;) {
        if (f->dir_at >= f->dir_used) {
            if (f->dir_done) break;
            zero(f->dir, DIR_BUFFER);
            i32 restart = f->dir_used == 0 && f->dir_at == 0;
            if (!CALL(fn_GetFileInformationByHandleEx, GetFileInformationByHandleEx)(
                    f->handle, restart ? 11 : 10, f->dir, DIR_BUFFER)) {
                u32 e = CALL(fn_GetLastError, GetLastError)();
                if (e == 18) { f->dir_done = 1; break; }      /* ERROR_NO_MORE_FILES */
                return put ? (i64)put : errno_of(e);
            }
            f->dir_used = DIR_BUFFER;
            f->dir_at = 0;
        }
        u8 *e = f->dir + f->dir_at;
        u32 next = rd32(e);
        u32 attributes = rd32(e + 56);
        u32 name_bytes = rd32(e + 60);
        u64 file_id = rd64(e + 96);
        const wchar *name = (const wchar *)(e + 104);
        char utf8[1024];
        i32 n = CALL(fn_WideCharToMultiByte, WideCharToMultiByte)(65001, 0, name, (i32)(name_bytes / 2),
                                                                  utf8, sizeof utf8 - 1, 0, 0);
        if (n < 0) n = 0;
        u64 reclen = (19 + (u64)n + 1 + 7) & ~7ull;
        if (put + reclen > size) {
            if (put == 0) return -EINVAL;
            break;
        }
        u8 *d = out + put;
        zero(d, reclen);
        wr64(d, file_id ? file_id : 1);
        wr64(d + 8, put + reclen);
        wr16(d + 16, (u32)reclen);
        /* A reparse point has its tag where others have the size of their extended attributes. A link isn't a folder, or what
           deletes a folder with all in it would go on where the link leads. */
        d[18] = leads_on(attributes, rd32(e + 64)) ? 10 : (attributes & FILE_ATTRIBUTE_DIRECTORY) ? 4 : 8;   /* DT_LNK, DT_DIR, DT_REG */
        for (i32 i = 0; i < n; i++) d[19 + i] = (u8)utf8[i];
        put += reclen;
        if (next == 0) f->dir_at = f->dir_used;
        else f->dir_at += next;
    }
    return (i64)put;
}

static i64 pipe_vector(void **iat, struct fd *f, struct iovec *v, i64 count) {
    u8 whole[4096];
    u64 total = 0, at = 0;
    for (i64 i = 0; i < count; i++) total += v[i].len;
    if (total > sizeof whole) return do_vector(iat, f, v, count, -1, 1);
    for (i64 i = 0; i < count; i++) for (u64 k = 0; k < v[i].len; k++) whole[at++] = v[i].base[k];
    return do_write(iat, f, whole, at, -1);
}

/* ------------------------------------------------------------------ sockets */
/* Winsock, loaded when a program makes its first socket. A socket's calls run without the lock, as they may block. */
enum {
    N_WSASocketW, N_bind, N_listen, N_accept, N_connect, N_send, N_recv, N_sendto, N_recvfrom, N_shutdown,
    N_getsockname, N_getpeername, N_getsockopt, N_setsockopt, N_ioctlsocket, N_WSAPoll, N_closesocket,
    N_WSAGetLastError, N_WSADuplicateSocketW, N_WSAIoctl, N_SetHandleInformation, N_COUNT
};

typedef i32 (API *fn_WSAStartup)(u32, void *);
typedef HANDLE (API *fn_WSASocketW)(i32, i32, i32, void *, u32, u32);
typedef i32 (API *fn_with_address)(HANDLE, const void *, i32);
typedef i32 (API *fn_listen)(HANDLE, i32);
typedef HANDLE (API *fn_accept)(HANDLE, void *, i32 *);
typedef i32 (API *fn_transfer)(HANDLE, void *, i32, i32);
typedef i32 (API *fn_sendto)(HANDLE, const void *, i32, i32, const void *, i32);
typedef i32 (API *fn_recvfrom)(HANDLE, void *, i32, i32, void *, i32 *);
typedef i32 (API *fn_name)(HANDLE, void *, i32 *);
typedef i32 (API *fn_getsockopt)(HANDLE, i32, i32, void *, i32 *);
typedef i32 (API *fn_setsockopt)(HANDLE, i32, i32, const void *, i32);
typedef i32 (API *fn_ioctlsocket)(HANDLE, i32, u32 *);
typedef i32 (API *fn_WSAPoll)(void *, u32, i32);
typedef i32 (API *fn_WSADuplicateSocketW)(HANDLE, u32, void *);
typedef i32 (API *fn_WSAIoctl)(HANDLE, u32, const void *, u32, void *, u32, u32 *, void *, void *);
typedef i32 (API *fn_SetHandleInformation)(HANDLE, u32, u32);
typedef u32 (API *fn_GetNetworkParams)(void *, u32 *);
typedef void (API *fn_Sleep)(u32);

#define NET(type, name) ((type)(st->net[N_##name]))
#define WSAEWOULDBLOCK 10035
#define WSAEMSGSIZE 10040
#define O_NONBLOCK 0x800
#define SOCK_NONBLOCK 0x800

static i64 net_error(u32 e) {
    switch (e) {
    case 10004: return -4;   case 10009: return -9;   case 10013: return -13;  case 10014: return -14;
    case 10022: return -22;  case 10024: return -24;  case 10035: return -11;  case 10036: return -115;
    case 10037: return -114; case 10038: return -88;  case 10039: return -89;  case 10040: return -90;
    case 10041: return -91;  case 10042: return -92;  case 10043: return -93;  case 10044: return -94;
    case 10045: return -95;  case 10046: return -96;  case 10047: return -97;  case 10048: return -98;
    case 10049: return -99;  case 10050: return -100; case 10051: return -101; case 10052: return -102;
    case 10053: return -103; case 10054: return -104; case 10055: return -105; case 10056: return -106;
    case 10057: return -107; case 10058: return -32;  case 10060: return -110; case 10061: return -111;
    case 10064: return -112; case 10065: return -113;
    default: return -EIO;
    }
}

static i64 net_failed(struct state *st) { return net_error(NET(fn_GetLastError, WSAGetLastError)()); }

/* Under the lock. */
static i64 net_start(void **iat, struct state *st) {
    if (st->net[N_COUNT - 1]) return 0;
    HANDLE ws = CALL(fn_LoadLibraryA, LoadLibraryA)("ws2_32.dll");
    HANDLE kernel = CALL(fn_LoadLibraryA, LoadLibraryA)("kernel32.dll");
    if (!ws || !kernel) return -97;
    /* The names, in the order of the enum, each ended by a zero. */
    const char *name = "WSASocketW\0bind\0listen\0accept\0connect\0send\0recv\0sendto\0recvfrom\0shutdown\0"
                       "getsockname\0getpeername\0getsockopt\0setsockopt\0ioctlsocket\0WSAPoll\0closesocket\0"
                       "WSAGetLastError\0WSADuplicateSocketW\0WSAIoctl\0SetHandleInformation\0";
    fn_WSAStartup start = (fn_WSAStartup)CALL(fn_GetProcAddress, GetProcAddress)(ws, "WSAStartup");
    u8 data[512];
    if (!start || start(0x0202, data)) return -97;
    void *found[N_COUNT];
    for (u32 i = 0; i < N_COUNT; i++) {
        found[i] = CALL(fn_GetProcAddress, GetProcAddress)(i == N_COUNT - 1 ? kernel : ws, name);
        if (!found[i]) return -97;
        name += cstrlen(name) + 1;
    }
    for (u32 i = 0; i < N_COUNT; i++) st->net[i] = found[i];
    return 0;
}

/* Linux's AF_INET6 is 10, Windows' 23. The rest of an address is the same. */
static i64 address_in(const u8 *from, i64 size, u8 *to) {
    size = (i32)size;
    if (!from) return -14;
    if (size < 2 || size > 128) return -EINVAL;
    for (i64 i = 0; i < size; i++) to[i] = from[i];
    u32 family = to[0] | to[1] << 8;
    if (family == 10) wr16(to, 23);
    else if (family != 2 && family != 0) return -97;
    return 0;
}

static void address_out(u8 *from, i32 size, u8 *to, i32 *room) {
    if (!to || !room) return;
    if ((from[0] | from[1] << 8) == 23) wr16(from, 10);
    if (from[0] == 0) size = 0;                         /* a stream's peer: Linux gives no address */
    for (i32 i = 0; i < size && i < *room; i++) to[i] = from[i];
    *room = size;
}

static void set_blocking(struct state *st, HANDLE s, u32 nonblocking) {
    NET(fn_ioctlsocket, ioctlsocket)(s, (i32)0x8004667e, &nonblocking);
}

static i64 do_socket(void **iat, struct state *st, i64 family, i64 kind, i64 protocol) {
    family = (i32)family; kind = (i32)kind;
    if (family != 2 && family != 10) return -97;
    i64 r = net_start(iat, st);
    if (r < 0) return r;
    /* Overlapped, and not inherited by a program that this one starts. */
    HANDLE s = NET(fn_WSASocketW, WSASocketW)(family == 10 ? 23 : 2, (i32)(kind & 0xf), (i32)protocol, 0, 0, 0x81);
    if (s == (HANDLE)(i64)-1) return net_failed(st);
    u32 off = 0, got;
    /* As on Linux: an IPv6 socket takes IPv4 too, and a datagram that found no one is no error for the next receive. */
    if (family == 10) NET(fn_setsockopt, setsockopt)(s, 41, 27, &off, 4);
    if ((kind & 0xf) == 2) NET(fn_WSAIoctl, WSAIoctl)(s, 0x9800000c, &off, 4, 0, 0, &got, 0, 0);
    if (kind & SOCK_NONBLOCK) set_blocking(st, s, 1);
    r = new_fd(st, s, K_SOCKET, 2 | (u32)(kind & O_NONBLOCK));
    if (r < 0) { NET(fn_CloseHandle, closesocket)(s); return r; }
    st->fds[r].datagrams = (kind & 0xf) == 2;
    return r;
}

/* Linux's (level, option) as Windows' level << 16 | option, or 0. */
static u32 option_of(u32 level, u32 option) {
    switch (level << 8 | option) {
    case 0x102: return 0xffff0004; case 0x103: return 0xffff1008; case 0x104: return 0xffff1007;
    case 0x106: return 0xffff0020; case 0x107: return 0xffff1001; case 0x108: return 0xffff1002;
    case 0x109: return 0xffff0008; case 0x114: return 0xffff1006; case 0x115: return 0xffff1005;
    case 0x601: return 0x00060001; case 0x604: return 0x00060003; case 0x605: return 0x00060011;
    case 0x606: return 0x00060010;
    case 0x002: return 4; case 0x020: return 9; case 0x021: return 10; case 0x022: return 11;
    case 0x023: return 12; case 0x024: return 13;
    case 0x2910: return 0x00290004; case 0x2912: return 0x0029000a; case 0x2913: return 0x0029000b;
    case 0x2914: return 0x0029000c; case 0x2915: return 0x0029000d; case 0x291a: return 0x0029001b;
    default: return 0;
    }
}

static i64 do_setsockopt(struct state *st, struct fd *f, u32 level, u32 option, const u8 *value, i64 size) {
    u32 o = option_of(level, option);
    size = (i32)size;
    if (!o || !value) return o ? -14 : -92;
    /* On Windows, SO_REUSEADDR lets two programs listen at one address; what Linux means by it for a stream,
       to bind again soon after a close, Windows always allows. */
    if (o == 0xffff0004 && !f->datagrams) return 0;
    u32 millis;
    if (o == 0xffff1006 || o == 0xffff1005) {
        if (size < 16) return -EINVAL;
        u64 seconds = rd64(value), micros = rd64(value + 8);
        if (micros >= 1000000) return -33;
        u64 all = seconds > 2000000 ? 2000000000 : seconds * 1000 + (micros + 999) / 1000;
        millis = (u32)all;
        value = (const u8 *)&millis;
        size = 4;
    }
    /* Windows may read more than it is told the value has, and so past the end of the caller's memory. */
    if (size < 4) return -EINVAL;
    u8 whole[64];
    zero(whole, sizeof whole);
    if (size > 64) size = 64;
    for (i64 i = 0; i < size; i++) whole[i] = value[i];
    return NET(fn_setsockopt, setsockopt)(f->handle, (i32)(o >> 16), (i32)(o & 0xffff), whole, (i32)size) ? net_failed(st) : 0;
}

static i64 do_getsockopt(struct state *st, struct fd *f, u32 level, u32 option, u8 *value, i32 *room) {
    u32 o = option_of(level, option);
    if (!o || !value || !room) return o ? -14 : -92;
    u8 got[16];
    zero(got, 16);
    i32 size = 4;
    if (NET(fn_getsockopt, getsockopt)(f->handle, (i32)(o >> 16), (i32)(o & 0xffff), got, &size)) return net_failed(st);
    size = 4;
    u32 v = rd32(got);
    if (o == 0xffff1007) wr32(got, v ? (u32)-net_error(v) : 0);
    if (o == 0xffff1006 || o == 0xffff1005) {
        wr64(got, v / 1000);
        wr64(got + 8, (u64)(v % 1000) * 1000);
        size = 16;
    }
    for (i32 i = 0; i < size && i < *room; i++) value[i] = got[i];
    if (size < *room) *room = size;
    return 0;
}

#define POLL_MOST 1024

struct wsapoll { HANDLE socket; u16 events, revents; };

static i64 do_poll(void **iat, struct state *st, u8 *entries, u64 count, i64 timeout) {
    timeout = (i32)timeout;
    if (count > POLL_MOST) return -EINVAL;
    struct wsapoll few[16], *w = few;
    if (count > 16) {
        w = CALL(fn_VirtualAlloc, VirtualAlloc)(0, count * sizeof(struct wsapoll), 0x3000, 4);
        if (!w) return -ENOMEM;
    }
    i64 ready = 0;
    u32 sockets = 0;
    CALL(fn_SRWLock, AcquireSRWLockShared)(&st->lock);
    for (u64 i = 0; i < count; i++) {
        u8 *e = entries + 8 * i;
        i32 fd = (i32)rd32(e);
        u32 want = e[4] | e[5] << 8, now = 0;
        struct fd *f = fd < 0 ? 0 : fd_of(st, fd);
        w[i].socket = (HANDLE)(i64)-1;
        w[i].events = w[i].revents = 0;
        if (f && f->kind == K_SOCKET) {
            w[i].socket = f->handle;
            w[i].events = (u16)((want & 1 ? 0x100 : 0) | (want & 4 ? 0x10 : 0));
            sockets++;
        } else if (fd >= 0) {
            now = f ? want & 5 : 0x20;                  /* a file is always ready */
            if (now) ready++;
        }
        wr16(e + 6, now);
    }
    CALL(fn_SRWLock, ReleaseSRWLockShared)(&st->lock);
    if (ready) timeout = 0;
    i64 r = 0;
    if (sockets) {
        i32 n = NET(fn_WSAPoll, WSAPoll)(w, (u32)count, (i32)timeout);
        if (n < 0) r = net_failed(st);
        for (u64 i = 0; n > 0 && i < count; i++) {
            u32 got = w[i].revents, now = 0;
            if (w[i].socket == (HANDLE)(i64)-1 || !got) continue;
            if (got & 0x300) now |= 1;
            if (got & 0x10) now |= 4;
            if (got & 1) now |= 8;
            if (got & 2) now |= 0x10 | (w[i].events & 0x100 ? 1 : 0);   /* Linux says readable too at the end */
            if (got & 4) now |= 0x20;
            wr16(entries + 8 * i + 6, now);
            if (now) ready++;
        }
    } else if (!ready && timeout) {
        CALL(fn_Sleep, Sleep)(timeout < 0 ? 0xffffffffu : (u32)timeout);
    }
    if (w != few) CALL(fn_VirtualFree, VirtualFree)(w, 0, 0x8000);
    return r < 0 ? r : ready;
}

/* The calls on a socket. `f` is a copy of its entry. */
static i64 socket_call(void **iat, struct state *st, i64 nr, i64 *a, struct fd *f) {
    u8 address[128];
    i32 size = 128;
    i64 r;
    zero(address, sizeof address);
    HANDLE s = f->handle;
    switch (nr) {
    case 42:                                            /* connect */
        if ((r = address_in((const u8 *)a[1], a[2], address)) < 0) return r;
        if (!NET(fn_with_address, connect)(s, address, (i32)a[2])) return 0;
        r = net_failed(st);
        return r == -EAGAIN ? -115 : r;
    case 43: case 288: {                                /* accept, accept4 */
        HANDLE t = NET(fn_accept, accept)(s, address, &size);
        if (t == (HANDLE)(i64)-1) return net_failed(st);
        u32 nonblocking = nr == 288 && (a[3] & SOCK_NONBLOCK);
        set_blocking(st, t, nonblocking);               /* Windows' takes this from the listener */
        NET(fn_SetHandleInformation, SetHandleInformation)(t, 1, 0);
        CALL(fn_SRWLock, AcquireSRWLockExclusive)(&st->lock);
        r = new_fd(st, t, K_SOCKET, 2 | (nonblocking ? O_NONBLOCK : 0));
        CALL(fn_SRWLock, ReleaseSRWLockExclusive)(&st->lock);
        if (r < 0) { NET(fn_CloseHandle, closesocket)(t); return r; }
        address_out(address, size, (u8 *)a[1], (i32 *)a[2]);
        return r;
    }
    case 1: case 44: {                                  /* write, sendto */
        i32 length = (u64)a[2] > 0x7fffffff ? 0x7fffffff : (i32)a[2];
        i32 flags = nr == 44 ? (i32)(a[3] & 5) : 0;     /* MSG_OOB and MSG_DONTROUTE; there is no SIGPIPE */
        i32 n;
        if (nr == 44 && a[4]) {
            if ((r = address_in((const u8 *)a[4], a[5], address)) < 0) return r;
            n = NET(fn_sendto, sendto)(s, (const void *)a[1], length, flags, address, (i32)a[5]);
        } else {
            n = NET(fn_transfer, send)(s, (void *)a[1], length, flags);
        }
        if (n >= 0) return n;
        r = net_failed(st);
        /* A datagram without an address, on a socket without a peer. */
        return r == -107 && f->datagrams ? -89 : r == -110 ? -EAGAIN : r;
    }
    case 0: case 45: {                                  /* read, recvfrom */
        i32 length = (u64)a[2] > 0x7fffffff ? 0x7fffffff : (i32)a[2];
        i32 flags = nr == 45 ? (i32)((a[3] & 3) | (a[3] & 0x100 ? 8 : 0)) : 0;
        if (nr == 45 && (a[3] & 0x40)) {                /* MSG_DONTWAIT */
            struct wsapoll w = {s, 0x100, 0};
            if (NET(fn_WSAPoll, WSAPoll)(&w, 1, 0) == 0) return -EAGAIN;
        }
        i32 n = NET(fn_recvfrom, recvfrom)(s, (void *)a[1], length, flags, address, &size);
        if (n < 0) {
            u32 e = NET(fn_GetLastError, WSAGetLastError)();
            if (e == WSAEMSGSIZE) n = length;           /* the rest of a long datagram is lost, as on Linux */
            else if (e == 10058) return 0;              /* reading was shut down */
            else if (e == 10060) return -EAGAIN;        /* SO_RCVTIMEO */
            else if (e == 10022 && f->datagrams) {      /* Windows wants a local address first; Linux would wait for one */
                return -EAGAIN;
            } else return net_error(e);
        }
        if (nr == 45) address_out(address, size, (u8 *)a[4], (i32 *)a[5]);
        return n;
    }
    case 48:                                            /* shutdown */
        return NET(fn_listen, shutdown)(s, (i32)a[1]) ? net_failed(st) : 0;
    case 49:                                            /* bind */
        if ((r = address_in((const u8 *)a[1], a[2], address)) < 0) return r;
        if (!NET(fn_with_address, bind)(s, address, (i32)a[2])) return 0;
        r = net_failed(st);
        return r == -EACCES ? -98 : r;                  /* taken by a program that shares it with no one */
    case 50:                                            /* listen */
        return NET(fn_listen, listen)(s, (i32)a[1]) ? net_failed(st) : 0;
    case 51: case 52:                                   /* getsockname, getpeername */
        if (nr == 51 ? NET(fn_name, getsockname)(s, address, &size) : NET(fn_name, getpeername)(s, address, &size))
            return net_failed(st);
        address_out(address, size, (u8 *)a[1], (i32 *)a[2]);
        return 0;
    case 54:
        return do_setsockopt(st, f, (u32)a[1], (u32)a[2], (const u8 *)a[3], a[4]);
    case 55:
        return do_getsockopt(st, f, (u32)a[1], (u32)a[2], (u8 *)a[3], (i32 *)a[4]);
    }
    return -ENOSYS;
}

/* readv and writev on a socket: a datagram is one message, so the parts are sent together if they are short. */
static i64 socket_vector(void **iat, struct state *st, struct fd *f, struct iovec *v, i64 count, int writing) {
    u8 whole[4096];
    u64 total = 0;
    for (i64 i = 0; i < count; i++) total += v[i].len;
    if (writing && total <= sizeof whole) {
        u64 at = 0;
        for (i64 i = 0; i < count; i++) for (u64 k = 0; k < v[i].len; k++) whole[at++] = v[i].base[k];
        i64 a[6] = {0, (i64)whole, (i64)at, 0, 0, 0};
        return socket_call(iat, st, 1, a, f);
    }
    i64 done = 0;
    for (i64 i = 0; i < count; i++) {
        if (!v[i].len) continue;
        i64 a[6] = {0, (i64)v[i].base, (i64)v[i].len, 0, 0, 0};
        i64 r = socket_call(iat, st, writing ? 1 : 0, a, f);
        if (r < 0) return done ? done : r;
        done += r;
        if ((u64)r < v[i].len || !writing) break;
    }
    return done;
}

static i64 dup_socket(void **iat, struct state *st, struct fd *f) {
    u8 info[640];
    if (NET(fn_WSADuplicateSocketW, WSADuplicateSocketW)(f->handle, CALL(fn_GetCurrentProcessId, GetCurrentProcessId)(), info))
        return net_failed(st);
    HANDLE s = NET(fn_WSASocketW, WSASocketW)(-1, -1, -1, info, 0, 0x81);
    if (s == (HANDLE)(i64)-1) return net_failed(st);
    u32 datagrams = f->datagrams;
    i64 r = new_fd(st, s, K_SOCKET, f->flags);
    if (r < 0) NET(fn_CloseHandle, closesocket)(s);
    else st->fds[r].datagrams = datagrams;
    return r;
}

/* ------------------------------------------------------------------ the two files that std's names need */
static u64 put_text(u8 *out, u64 at, const char *text) { while (*text) out[at++] = (u8)*text++; return at; }

/* Windows' own hosts file, after the names that every PC has. */
static i64 open_hosts(void **iat, struct state *st) {
    u8 *d = CALL(fn_VirtualAlloc, VirtualAlloc)(0, 1 << 20, 0x3000, 4);
    if (!d) return -ENOMEM;
    u64 at = 0;
    i64 real = do_open(iat, st, AT_FDCWD, "C:\\Windows\\System32\\drivers\\etc\\hosts", 0);
    if (real >= 0) {
        i64 n;
        while (at < (1 << 20) - 256 && (n = do_read(iat, &st->fds[real], d + at, (1 << 20) - 256 - at, -1)) > 0) at += (u64)n;
        do_close(iat, st, real);
    }
    at = put_text(d, at, "\n127.0.0.1 localhost\n::1 localhost\n");
    i64 fd = new_fd(st, 0, K_MEMORY, 0);
    if (fd < 0) { CALL(fn_VirtualFree, VirtualFree)(d, 0, 0x8000); return fd; }
    st->fds[fd].dir = d;
    st->fds[fd].dir_used = (u32)at;
    return fd;
}

typedef HANDLE (API *fn_LoadLibraryExW)(const wchar *, HANDLE, u32);

/* Windows looks for a DLL beside the program first, and so in a folder of downloads. One of Windows' own is taken from its
   system folder here, whatever lies beside the program. */
static HANDLE load_library(void **iat, const char *name) {
    fn_LoadLibraryExW load = (fn_LoadLibraryExW)CALL(fn_GetProcAddress, GetProcAddress)(
        CALL(fn_LoadLibraryA, LoadLibraryA)("kernel32.dll"), "LoadLibraryExW");
    wchar wide[1024];
    if (!load || CALL(fn_MultiByteToWideChar, MultiByteToWideChar)(65001, 8, name, -1, wide, 1024) <= 0) return 0;
    int is_name = 1;
    for (u32 i = 0; wide[i]; i++) if (wide[i] == '\\' || wide[i] == '/' || wide[i] == ':') is_name = 0;
    HANDLE h = is_name ? load(wide, 0, 0x800) : 0;      /* LOAD_LIBRARY_SEARCH_SYSTEM32 */
    return h ? h : load(wide, 0, 0);
}

/* The name servers that Windows uses, as /etc/resolv.conf lists them. */
static i64 open_resolv(void **iat, struct state *st) {
    HANDLE help = load_library(iat, "iphlpapi.dll");
    fn_GetNetworkParams get = help ? (fn_GetNetworkParams)CALL(fn_GetProcAddress, GetProcAddress)(help, "GetNetworkParams") : 0;
    if (!get) return -ENOENT;
    u32 room = 65536;
    u8 *info = CALL(fn_VirtualAlloc, VirtualAlloc)(0, 65536 + 8192, 0x3000, 4);
    if (!info) return -ENOMEM;
    if (get(info, &room)) { CALL(fn_VirtualFree, VirtualFree)(info, 0, 0x8000); return -ENOENT; }
    /* FIXED_INFO: host name [132], domain name [132], current server, then the first IP_ADDR_STRING. The text
       goes after it. */
    u8 *d = info + 65536;
    u64 at = 0;
    if (info[132]) { at = put_text(d, at, "search "); at = put_text(d, at, (const char *)info + 132); d[at++] = '\n'; }
    const u8 *server = info + 272;
    for (u32 i = 0; server && i < 32; i++) {
        if (server[8]) { at = put_text(d, at, "nameserver "); at = put_text(d, at, (const char *)server + 8); d[at++] = '\n'; }
        server = *(const u8 *const *)server;
    }
    for (u64 i = 0; i < at; i++) info[i] = d[i];
    i64 fd = new_fd(st, 0, K_MEMORY, 0);
    if (fd < 0) { CALL(fn_VirtualFree, VirtualFree)(info, 0, 0x8000); return fd; }
    st->fds[fd].dir = info;
    st->fds[fd].dir_used = (u32)at;
    return fd;
}

static int same_text(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }

static void close_socket(struct state *st, HANDLE s) { NET(fn_closesocket, closesocket)(s); }

struct args { i64 a[6]; };

#define A0 (a->a[0])
#define A1 (a->a[1])
#define A2 (a->a[2])
#define A3 (a->a[3])
#define A4 (a->a[4])
#define A5 (a->a[5])

/* ------------------------------------------------------------------ Win32 for programs */
/* System calls above 0x7000 are Windows' own: a program loads a DLL, finds a function and calls it
   with up to 16 integer arguments (Microsoft's order). Windows calls back a window procedure, which
   Rattle code can't be; emu.c gives one that queues each message for the program to read, answers
   WM_PAINT by leaving the window to the program, and ends the message loop when a window is destroyed. */

#define WM_DESTROY 0x0002
#define WM_PAINT 0x000F
#define WM_CLOSE 0x0010
#define WM_ERASEBKGND 0x0014

/* dispatch.S's window_procedure_entry puts r11 in the fifth argument. */

__attribute__((used, ms_abi)) i64 window_procedure(HANDLE window, u32 message, u64 wparam, i64 lparam,
                                                   struct state *st) {
    void **iat = st->iat;
    CALL(fn_SRWLock, AcquireSRWLockExclusive)(&st->events_lock);
    if (st->events_count < EVENTS) {
        struct event *e = &st->events[(st->events_head + st->events_count) % EVENTS];
        e->window = (u64)window;
        e->message = message;
        e->wparam = wparam;
        e->lparam = (u64)lparam;
        st->events_count++;
    }
    CALL(fn_SRWLock, ReleaseSRWLockExclusive)(&st->events_lock);
    if (message == WM_PAINT) return 0;              /* the program paints when it reads it */
    if (message == WM_ERASEBKGND) return 1;
    if (message == WM_CLOSE && st->keeps_open) return 0;
    if (message == WM_DESTROY) { ((fn_PostQuitMessage)st->procedure_quit)(0); return 0; }
    return ((fn_DefWindowProcW)st->procedure_default)(window, message, wparam, lparam);
}

static i64 win32(void **iat, struct state *st, i64 nr, struct args *a) {
    switch (nr) {
    case 0x7000: {                                  /* win32_library(name) */
        HANDLE h = load_library(iat, (const char *)A0);
        return h ? (i64)h : errno_of(CALL(fn_GetLastError, GetLastError)());
    }
    case 0x7001: {                                  /* win32_symbol(library, name) */
        void *f = CALL(fn_GetProcAddress, GetProcAddress)((HANDLE)A0, (const char *)A1);
        return f ? (i64)f : -ENOENT;
    }
    case 0x7002: {                                  /* win32_call(function, arguments, count) */
        u64 v[16];
        u64 n = (u64)A2 > 16 ? 16 : (u64)A2;
        for (u64 i = 0; i < 16; i++) v[i] = i < n ? ((u64 *)A1)[i] : 0;
        /* Microsoft's convention passes a floating-point argument among the first four in xmm0-xmm3: they get the
           same bits, so a function finds each argument where it looks. */
        __asm__ volatile("movq xmm0, %0\n\tmovq xmm1, %1\n\tmovq xmm2, %2\n\tmovq xmm3, %3" : : "r"(v[0]), "r"(v[1]), "r"(v[2]), "r"(v[3]));
        return (i64)((fn_any)A0)(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7],
                                 v[8], v[9], v[10], v[11], v[12], v[13], v[14], v[15]);
    }
    case 0x7003: {                                  /* win32_window_procedure() */
        if (!st->procedure) {
            if (!st->user32) st->user32 = CALL(fn_LoadLibraryA, LoadLibraryA)("user32.dll");
            if (!st->user32) return -ENOENT;
            st->procedure_default = CALL(fn_GetProcAddress, GetProcAddress)(st->user32, "DefWindowProcW");
            st->procedure_quit = CALL(fn_GetProcAddress, GetProcAddress)(st->user32, "PostQuitMessage");
            u8 *t = CALL(fn_VirtualAlloc, VirtualAlloc)(0, 4096, 0x3000, 4);
            if (!t) return -ENOMEM;
            u64 state = (u64)st, entry;
            __asm__("lea %0, [rip + window_procedure_entry]" : "=r"(entry));
            t[0] = 0x49; t[1] = 0xbb; wr64(t + 2, state);     /* mov r11, state */
            t[10] = 0x48; t[11] = 0xb8; wr64(t + 12, entry);  /* mov rax, entry */
            t[20] = 0xff; t[21] = 0xe0;                        /* jmp rax */
            u32 old;
            CALL(fn_VirtualProtect, VirtualProtect)(t, 4096, 0x20, &old);
            st->procedure = t;
        }
        return (i64)st->procedure;
    }
    case 0x7004: {                                  /* win32_next_event(event) */
        i64 got = 0;
        CALL(fn_SRWLock, AcquireSRWLockExclusive)(&st->events_lock);
        if (st->events_count) {
            struct event *e = &st->events[st->events_head];
            u8 *out = (u8 *)A0;
            wr64(out, e->window); wr64(out + 8, e->message); wr64(out + 16, e->wparam); wr64(out + 24, e->lparam);
            st->events_head = (st->events_head + 1) % EVENTS;
            st->events_count--;
            got = 1;
        }
        CALL(fn_SRWLock, ReleaseSRWLockExclusive)(&st->events_lock);
        return got;
    }
    case 0x7005:                                    /* win32_keep_open(yes) */
        st->keeps_open = A0 != 0;
        return 0;
    default:
        return -ENOSYS;
    }
}

/* ------------------------------------------------------------------ the entry */

static i64 call_locked(void **iat, struct state *st, i64 nr, struct args *a);

/* Called by dispatch.S on the thread's Windows stack: `cell` is the runtime's cell (state, TLS
   index), and the import table follows it. */
__attribute__((used, ms_abi)) i64 emulate(i64 nr, struct args *a, void **iat, u64 *cell) {
    struct state *st = (struct state *)__atomic_load_n(&cell[0], __ATOMIC_ACQUIRE);
    if (!st) {
        st = init(iat, cell);
        if (!st) return -ENOMEM;
    }
    /* Windows' own calls; they may block (a message loop) or call back, so take no lock. */
    if (nr >= 0x7000 && nr < 0x7100) return win32(iat, st, nr, a);
    if (nr == 7) return do_poll(iat, st, (u8 *)A0, (u64)A1, A2);
    if (nr == 271) {                                    /* ppoll: its time is a timespec */
        i64 *t = (i64 *)A2;
        i64 millis = !t ? -1 : t[0] > 2000000 ? 2000000000 : t[0] * 1000 + (t[1] + 999999) / 1000000;
        return do_poll(iat, st, (u8 *)A0, (u64)A1, millis);
    }
    /* What may wait for someone else (a pipe, a socket, the keyboard) doesn't hold the lock: the one that it waits
       for may be another thread of this program. A file's reads and writes hold it, as one at an offset moves the
       file's position and puts it back. */
    int reads = nr == 0 || nr == 19;
    int writes = nr == 1 || nr == 20 || ((nr == 296 || nr == 328) && A3 < 0);
    int sockets = (nr >= 42 && nr <= 55 && nr != 46 && nr != 47 && nr != 53) || nr == 288;
    if (reads || writes || sockets) {
        struct fd copy;
        CALL(fn_SRWLock, AcquireSRWLockShared)(&st->lock);
        struct fd *f = fd_of(st, A0);
        if (f) copy = *f;
        CALL(fn_SRWLock, ReleaseSRWLockShared)(&st->lock);
        if (!f) return -EBADF;
        if (copy.kind == K_SOCKET) {
            if (nr != 0 && nr != 1 && !sockets) return socket_vector(iat, st, &copy, (struct iovec *)A1, A2, writes);
            return socket_call(iat, st, nr, a->a, &copy);
        }
        if (sockets) return -88;                        /* ENOTSOCK */
        if (copy.kind == K_CONSOLE && reads) {
            if (nr == 0) return console_read(iat, st, copy.handle, (u8 *)A1, (u64)A2);
            struct iovec *v = (struct iovec *)A1;
            for (i64 i = 0; i < A2; i++) if (v[i].len) return console_read(iat, st, copy.handle, v[i].base, v[i].len);
            return 0;
        }
        if (copy.kind == K_PIPE) {
            if (nr == 0) return do_read(iat, &copy, (u8 *)A1, (u64)A2, -1);
            if (nr == 1) return do_write(iat, &copy, (const u8 *)A1, (u64)A2, -1);
            return reads ? do_vector(iat, &copy, (struct iovec *)A1, A2, -1, 0)
                         : pipe_vector(iat, &copy, (struct iovec *)A1, A2);
        }
    }
    CALL(fn_SRWLock, AcquireSRWLockExclusive)(&st->lock);
    i64 r = call_locked(iat, st, nr, a);
    CALL(fn_SRWLock, ReleaseSRWLockExclusive)(&st->lock);
    return r;
}

static i64 call_locked(void **iat, struct state *st, i64 nr, struct args *a) {
    struct fd *f;
    struct meta m;
    i64 r, error;
    switch (nr) {
    case 0:                                             /* read */
        if (!(f = fd_of(st, A0))) return -EBADF;
        return do_read(iat, f, (u8 *)A1, (u64)A2, -1);
    case 17:                                            /* pread64 */
        if (!(f = fd_of(st, A0))) return -EBADF;
        if (A3 < 0) return -EINVAL;
        return do_read(iat, f, (u8 *)A1, (u64)A2, A3);
    case 19:                                            /* readv */
        if (!(f = fd_of(st, A0))) return -EBADF;
        return do_vector(iat, f, (struct iovec *)A1, A2, -1, 0);
    case 295: case 327:                                 /* preadv, preadv2: at -1, where the file is */
        if (!(f = fd_of(st, A0))) return -EBADF;
        return do_vector(iat, f, (struct iovec *)A1, A2, A3 < 0 ? -1 : A3, 0);
    case 41:                                            /* socket */
        return do_socket(iat, st, A0, A1, A2);
    case 53:                                            /* socketpair: only of Unix sockets, which are not here */
        return -97;
    case 1:                                             /* write */
        if (!(f = fd_of(st, A0))) return -EBADF;
        return do_write(iat, f, (const u8 *)A1, (u64)A2, -1);
    case 18:                                            /* pwrite64 */
        if (!(f = fd_of(st, A0))) return -EBADF;
        return do_write(iat, f, (const u8 *)A1, (u64)A2, A3);
    case 20:                                            /* writev */
        if (!(f = fd_of(st, A0))) return -EBADF;
        return do_vector(iat, f, (struct iovec *)A1, A2, -1, 1);
    case 296: case 328:                                 /* pwritev, pwritev2 */
        if (!(f = fd_of(st, A0))) return -EBADF;
        return do_vector(iat, f, (struct iovec *)A1, A2, A3, 1);
    case 2:                                             /* open */
        A3 = A2; A2 = A1; A1 = A0; A0 = AT_FDCWD;
        __attribute__((fallthrough));
    case 257:                                           /* openat */
        if (A1 && same_text((const char *)A1, "/dev/null")) return new_fd(st, 0, K_NULL, (u32)A2);
        if (A1 && same_text((const char *)A1, "/etc/hosts")) return open_hosts(iat, st);
        if (A1 && same_text((const char *)A1, "/etc/resolv.conf")) return open_resolv(iat, st);
        return do_open(iat, st, A0, (const char *)A1, (u64)A2);
    case 3:                                             /* close */
        return do_close(iat, st, A0);
    case 8: {                                           /* lseek */
        if (!(f = fd_of(st, A0))) return -EBADF;
        if (f->kind == K_NULL) return 0;
        if (f->kind != K_FILE) return -ESPIPE;
        i64 to = 0;
        if (!CALL(fn_SetFilePointerEx, SetFilePointerEx)(f->handle, A1, &to, (u32)A2))
            return errno_of(CALL(fn_GetLastError, GetLastError)());
        return to;
    }
    case 5:                                             /* fstat */
        if (!(f = fd_of(st, A0))) return -EBADF;
        if ((r = meta_of(iat, f, &m)) < 0) return r;
        fill_stat((u8 *)A1, &m);
        return 0;
    case 4: case 6:                                     /* stat, lstat */
        if ((r = meta_at(iat, st, AT_FDCWD, (const char *)A0, nr == 6 ? 0x100 : 0, &m)) < 0) return r;
        fill_stat((u8 *)A1, &m);
        return 0;
    case 262:                                           /* newfstatat */
        if ((r = meta_at(iat, st, A0, (const char *)A1, (u64)A3, &m)) < 0) return r;
        fill_stat((u8 *)A2, &m);
        return 0;
    case 332:                                           /* statx */
        if ((r = meta_at(iat, st, A0, (const char *)A1, (u64)A2, &m)) < 0) return r;
        fill_statx((u8 *)A4, &m);
        return 0;
    case 217:                                           /* getdents64 */
        if (!(f = fd_of(st, A0))) return -EBADF;
        return do_getdents(iat, f, (u8 *)A1, (u64)A2);
    case 79: {                                          /* getcwd */
        u32 n = CALL(fn_GetCurrentDirectoryW, GetCurrentDirectoryW)(PATH_UNITS, st->path_a);
        if (n == 0 || n >= PATH_UNITS) return -ERANGE;
        r = linux_path(iat, st->path_a, (char *)A0, (u64)A1);
        return r < 0 ? r : r + 1;
    }
    case 80:                                            /* chdir */
        if ((r = win_path(iat, (const char *)A0, 0, st->path_a)) < 0) return r;
        if (!CALL(fn_SetCurrentDirectoryW, SetCurrentDirectoryW)(st->path_a))
            return errno_of(CALL(fn_GetLastError, GetLastError)());
        return 0;
    case 83: case 258: {                                /* mkdir, mkdirat */
        const wchar *base = nr == 83 ? 0 : dir_base(st, A0, &error);
        if (nr == 258 && error) return error;
        if ((r = win_path(iat, (const char *)(nr == 83 ? A0 : A1), base, st->path_a)) < 0) return r;
        if (!CALL(fn_CreateDirectoryW, CreateDirectoryW)(st->path_a, 0))
            return errno_of(CALL(fn_GetLastError, GetLastError)());
        return 0;
    }
    case 84: case 87: case 263: {                       /* rmdir, unlink, unlinkat */
        const wchar *base = nr == 263 ? dir_base(st, A0, &error) : 0;
        if (nr == 263 && error) return error;
        if ((r = win_path(iat, (const char *)(nr == 263 ? A1 : A0), base, st->path_a)) < 0) return r;
        int dir = nr == 84 || (nr == 263 && (A2 & AT_REMOVEDIR));
        i32 ok = dir ? CALL(fn_RemoveDirectoryW, RemoveDirectoryW)(st->path_a)
                     : CALL(fn_DeleteFileW, DeleteFileW)(st->path_a);
        if (!ok) {
            u32 e = CALL(fn_GetLastError, GetLastError)();
            /* A link to a folder goes as a folder does, and what it leads to stays. */
            if (!dir && e == 5 && is_link_at(iat, st->path_a) && CALL(fn_RemoveDirectoryW, RemoveDirectoryW)(st->path_a)) return 0;
            return (!dir && e == 5 && (CALL(fn_GetFileAttributesW, GetFileAttributesW)(st->path_a) & 0x10)) ? -EISDIR : errno_of(e);
        }
        return 0;
    }
    case 82: case 264: case 316: {                     /* rename, renameat, renameat2 */
        const char *from = (const char *)(nr == 82 ? A0 : A1);
        const char *to = (const char *)(nr == 82 ? A1 : A3);
        const wchar *base_from = nr == 82 ? 0 : dir_base(st, A0, &error);
        if (nr != 82 && error) return error;
        const wchar *base_to = nr == 82 ? 0 : dir_base(st, A2, &error);
        if (nr != 82 && error) return error;
        if ((r = win_path(iat, from, base_from, st->path_a)) < 0) return r;
        if ((r = win_path(iat, to, base_to, st->path_b)) < 0) return r;
        u32 replace = (nr == 316 && (A4 & 1)) ? 0 : 1;   /* RENAME_NOREPLACE */
        if (!CALL(fn_MoveFileExW, MoveFileExW)(st->path_a, st->path_b, replace | 2))
            return errno_of(CALL(fn_GetLastError, GetLastError)());
        return 0;
    }
    case 76: case 77: {                                 /* truncate, ftruncate */
        HANDLE h;
        i64 opened = -1;
        if (nr == 76) {
            if ((opened = do_open(iat, st, AT_FDCWD, (const char *)A0, O_WRONLY)) < 0) return opened;
            h = st->fds[opened].handle;
        } else {
            if (!(f = fd_of(st, A0))) return -EBADF;
            h = f->handle;
        }
        i64 saved = 0;
        CALL(fn_SetFilePointerEx, SetFilePointerEx)(h, 0, &saved, 1);
        i32 ok = CALL(fn_SetFilePointerEx, SetFilePointerEx)(h, A1, 0, 0) && CALL(fn_SetEndOfFile, SetEndOfFile)(h);
        u32 e = ok ? 0 : CALL(fn_GetLastError, GetLastError)();
        CALL(fn_SetFilePointerEx, SetFilePointerEx)(h, saved, 0, 0);
        if (opened >= 0) do_close(iat, st, opened);
        return ok ? 0 : errno_of(e);
    }
    case 74: case 75:                                   /* fsync, fdatasync */
        if (!(f = fd_of(st, A0))) return -EBADF;
        if (f->kind == K_FILE) CALL(fn_FlushFileBuffers, FlushFileBuffers)(f->handle);
        return 0;
    case 21: case 269: case 439: {                      /* access, faccessat, faccessat2 */
        const wchar *base = nr == 21 ? 0 : dir_base(st, A0, &error);
        if (nr != 21 && error) return error;
        if ((r = win_path(iat, (const char *)(nr == 21 ? A0 : A1), base, st->path_a)) < 0) return r;
        u32 attributes = CALL(fn_GetFileAttributesW, GetFileAttributesW)(st->path_a);
        if (attributes == 0xffffffffu) return errno_of(CALL(fn_GetLastError, GetLastError)());
        u64 mode = (u64)(nr == 21 ? A1 : A2);
        if ((mode & 2) && (attributes & FILE_ATTRIBUTE_READONLY) && !(attributes & FILE_ATTRIBUTE_DIRECTORY)) return -EACCES;
        return 0;
    }
    case 89: case 267:                                  /* readlink, readlinkat: no links here */
        return -EINVAL;
    case 32: case 33: case 292: {                       /* dup, dup2, dup3 */
        if (!(f = fd_of(st, A0))) return -EBADF;
        if (f->kind == K_MEMORY) return -EINVAL;
        if (f->kind == K_NULL && !f->handle && nr == 32) return new_fd(st, 0, K_NULL, f->flags);
        if (f->kind == K_SOCKET) return nr == 32 ? dup_socket(iat, st, f) : -EINVAL;
        HANDLE copy;
        HANDLE self = CALL(fn_GetCurrentProcess, GetCurrentProcess)();
        if (!CALL(fn_DuplicateHandle, DuplicateHandle)(self, f->handle, self, &copy, 0, 0, 2))
            return errno_of(CALL(fn_GetLastError, GetLastError)());
        if (nr == 32) {
            r = new_fd(st, copy, f->kind, f->flags);
            if (r < 0) CALL(fn_CloseHandle, CloseHandle)(copy);
            return r;
        }
        A1 = (i32)A1;
        if (A1 < 0 || A1 >= MAX_FDS) { CALL(fn_CloseHandle, CloseHandle)(copy); return -EBADF; }
        if (A1 == (i32)A0) { CALL(fn_CloseHandle, CloseHandle)(copy); return nr == 292 ? -EINVAL : A1; }
        if (st->fds[A1].kind != K_FREE) do_close(iat, st, A1);
        zero(&st->fds[A1], sizeof(struct fd));
        st->fds[A1].handle = copy;
        st->fds[A1].kind = f->kind == K_DIR ? K_FILE : f->kind;
        st->fds[A1].flags = f->flags;
        return A1;
    }
    case 22: case 293: {                                /* pipe, pipe2 */
        HANDLE ends[2];
        if (!CALL(fn_CreatePipe, CreatePipe)(&ends[0], &ends[1], 0, 65536))
            return errno_of(CALL(fn_GetLastError, GetLastError)());
        i64 rd = new_fd(st, ends[0], K_PIPE, 0);
        i64 wr = rd < 0 ? rd : new_fd(st, ends[1], K_PIPE, O_WRONLY);
        if (wr < 0) {
            if (rd >= 0) do_close(iat, st, rd);
            CALL(fn_CloseHandle, CloseHandle)(ends[1]);
            return wr;
        }
        ((i32 *)A0)[0] = (i32)rd;
        ((i32 *)A0)[1] = (i32)wr;
        return 0;
    }
    case 72: {                                          /* fcntl */
        if (!(f = fd_of(st, A0))) return -EBADF;
        switch (A1) {
        case 1: case 2: return 0;                       /* F_GETFD, F_SETFD */
        case 4:                                         /* F_SETFL */
            if (f->kind == K_SOCKET) {
                set_blocking(st, f->handle, (A2 & O_NONBLOCK) != 0);
                f->flags = (f->flags & ~(u32)O_NONBLOCK) | (u32)(A2 & O_NONBLOCK);
            }
            return 0;
        case 3: return f->flags;                        /* F_GETFL */
        case 0: case 1030: {                            /* F_DUPFD, F_DUPFD_CLOEXEC */
            struct args d = {{A0, 0, 0, 0, 0, 0}};
            return call_locked(iat, st, 32, &d);
        }
        default: return -EINVAL;
        }
    }
    case 16:                                            /* ioctl: a socket's FIONBIO and FIONREAD; TCGETS (is it a terminal?) */
        if (!(f = fd_of(st, A0))) return -EBADF;
        if (f->kind == K_SOCKET && (u32)A1 == 0x5421) {
            u32 on = *(const u32 *)A2 != 0;
            set_blocking(st, f->handle, on);
            f->flags = (f->flags & ~(u32)O_NONBLOCK) | (on ? O_NONBLOCK : 0);
            return 0;
        }
        if (f->kind == K_SOCKET && (u32)A1 == 0x541b)
            return NET(fn_ioctlsocket, ioctlsocket)(f->handle, 0x4004667f, (u32 *)A2) ? net_failed(st) : 0;
        if ((u64)A1 == 0x5401) {
            u32 mode;
            return f->kind == K_CONSOLE && CALL(fn_GetConsoleMode, GetConsoleMode)(f->handle, &mode) ? 0 : -ENOTTY;
        }
        return -ENOTTY;
    case 39: return CALL(fn_GetCurrentProcessId, GetCurrentProcessId)();
    case 186: return CALL(fn_GetCurrentProcessId, GetCurrentThreadId)();
    case 110: return 1;                                 /* getppid */
    case 102: case 104: case 107: case 108: return 1000;    /* uid and gid */
    case 63: {                                          /* uname */
        u8 *u = (u8 *)A0;
        zero(u, 6 * 65);
        const char *fields = "Windows\0\0" "10.0\0" "rattle-windows\0" "x86_64";
        u32 name = 64;
        CALL(fn_GetComputerNameA, GetComputerNameA)((char *)u + 65, &name);
        const char *p = fields;
        for (int i = 0; p[i]; i++) u[i] = (u8)p[i];
        p = fields + 9;
        for (int i = 0; p[i]; i++) u[130 + i] = (u8)p[i];
        p = fields + 14;
        for (int i = 0; p[i]; i++) u[195 + i] = (u8)p[i];
        p = fields + 29;
        for (int i = 0; p[i]; i++) u[260 + i] = (u8)p[i];
        return 0;
    }
    case 204: {                                         /* sched_getaffinity: one bit per processor */
        u32 n = CALL(fn_GetActiveProcessorCount, GetActiveProcessorCount)(0xffff);
        u64 size = (u64)A1;
        u8 *mask = (u8 *)A2;
        if (size < 8) return -EINVAL;
        zero(mask, size);
        for (u32 i = 0; i < n && i / 8 < size; i++) mask[i / 8] |= (u8)(1 << (i % 8));
        return 8;
    }
    case 229: {                                         /* clock_getres: 100 ns */
        if (A1) { wr64((u8 *)A1, 0); wr64((u8 *)A1 + 8, 100); }
        return 0;
    }
    case 90: case 91: case 268: case 452: {             /* chmod, fchmod, fchmodat, fchmodat2: read-only or not */
        if (nr == 91) {
            if (!(f = fd_of(st, A0))) return -EBADF;
            return f->kind == K_FILE ? change_attributes(iat, f->handle, 0, (u32)A1) : 0;
        }
        const wchar *base = nr == 90 ? 0 : dir_base(st, A0, &error);
        if (nr != 90 && error) return error;
        if ((r = win_path(iat, (const char *)(nr == 90 ? A0 : A1), base, st->path_a)) < 0) return r;
        HANDLE h = open_attributes(iat, st->path_a);
        if (h == INVALID_HANDLE) return errno_of(CALL(fn_GetLastError, GetLastError)());
        r = change_attributes(iat, h, 0, (u32)(nr == 90 ? A1 : A2));
        CALL(fn_CloseHandle, CloseHandle)(h);
        return r;
    }
    case 280: {                                         /* utimensat, and futimens with no path */
        if (!A1) {
            if (!(f = fd_of(st, A0))) return -EBADF;
            return f->kind == K_FILE ? change_attributes(iat, f->handle, (const i64 *)A2, 0) : -EINVAL;
        }
        const wchar *base = dir_base(st, A0, &error);
        if (error) return error;
        if ((r = win_path(iat, (const char *)A1, base, st->path_a)) < 0) return r;
        HANDLE h = open_attributes(iat, st->path_a);
        if (h == INVALID_HANDLE) return errno_of(CALL(fn_GetLastError, GetLastError)());
        r = change_attributes(iat, h, (const i64 *)A2, 0);
        CALL(fn_CloseHandle, CloseHandle)(h);
        return r;
    }
    case 92: case 93: case 94: case 260:
        return -EPERM;                                  /* chown: Windows' owners aren't numbers */
    default:
        return -ENOSYS;
    }
}
