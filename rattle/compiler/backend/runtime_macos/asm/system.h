/* Copyright 2026 Qubitpage
 * SPDX-License-Identifier: Apache-2.0
 *
 * The functions of macOS and iOS that the runtime calls. dyld puts their addresses in the table that follows the runtime's
 * cell, in this order. All are public. build.sh makes ../src/imports.rt from this list, so each has a line of its own.
 *
 * Where C's `...` starts, Apple's calling convention passes everything on the stack. So these prototypes name all eight
 * registers first, and what `...` stands for comes ninth. */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;
typedef int i32;
typedef long i64;

typedef struct { i64 s, ns; } Time;

#define SIX i64, i64, i64, i64, i64, i64
#define FUNCTIONS(X, W) \
    X(__error, i32 *, (void)) \
    X(_exit, void, (i32)) \
    X(_NSGetEnviron, char ***, (void)) \
    X(_NSGetExecutablePath, i32, (char *, u32 *)) \
    X(accept, i32, (i32, void *, u32 *)) \
    X(arc4random_buf, void, (void *, u64)) \
    X(bind, i32, (i32, const void *, u32)) \
    X(chdir, i32, (const char *)) \
    X(clock_getres, i32, (u32, Time *)) \
    X(clock_gettime, i32, (u32, Time *)) \
    X(close, i32, (i32)) \
    X(connect, i32, (i32, const void *, u32)) \
    X(dup, i32, (i32)) \
    X(dup2, i32, (i32, i32)) \
    X(faccessat, i32, (i32, const char *, i32, i32)) \
    X(fchdir, i32, (i32)) \
    X(fchmod, i32, (i32, u32)) \
    X(fchmodat, i32, (i32, const char *, u32, i32)) \
    X(fchown, i32, (i32, u32, u32)) \
    X(fchownat, i32, (i32, const char *, u32, u32, i32)) \
    X(fcntl, i32, (i32, i32, SIX, i64)) \
    X(fgetxattr, i64, (i32, const char *, void *, u64, u32, i32)) \
    X(flistxattr, i64, (i32, char *, u64, i32)) \
    X(flock, i32, (i32, i32)) \
    X(fremovexattr, i32, (i32, const char *, i32)) \
    X(fsetxattr, i32, (i32, const char *, const void *, u64, u32, i32)) \
    X(fstat, i32, (i32, void *)) \
    X(fstatat, i32, (i32, const char *, void *, i32)) \
    X(fstatfs, i32, (i32, void *)) \
    X(fsync, i32, (i32)) \
    X(ftruncate, i32, (i32, i64)) \
    X(futimens, i32, (i32, const Time *)) \
    X(getattrlistbulk, i32, (i32, void *, void *, u64, u64)) \
    X(getcwd, char *, (char *, u64)) \
    X(getegid, u32, (void)) \
    X(geteuid, u32, (void)) \
    X(getgid, u32, (void)) \
    X(getgroups, i32, (i32, u32 *)) \
    X(getpeereid, i32, (i32, u32 *, u32 *)) \
    X(getpeername, i32, (i32, void *, u32 *)) \
    X(getpgid, i32, (i32)) \
    X(getpid, i32, (void)) \
    X(getppid, i32, (void)) \
    X(getpriority, i32, (i32, u32)) \
    X(getrlimit, i32, (i32, u64 *)) \
    X(getrusage, i32, (i32, void *)) \
    X(getsid, i32, (i32)) \
    X(getsockname, i32, (i32, void *, u32 *)) \
    X(getsockopt, i32, (i32, i32, i32, void *, u32 *)) \
    X(getuid, u32, (void)) \
    X(getxattr, i64, (const char *, const char *, void *, u64, u32, i32)) \
    X(ioctl, i32, (i32, u64, SIX, void *)) \
    X(kevent, i32, (i32, const void *, i32, void *, i32, const Time *)) \
    X(kqueue, i32, (void)) \
    X(linkat, i32, (i32, const char *, i32, const char *, i32)) \
    X(listen, i32, (i32, i32)) \
    X(listxattr, i64, (const char *, char *, u64, i32)) \
    X(lseek, i64, (i32, i64, i32)) \
    X(mkdirat, i32, (i32, const char *, u32)) \
    X(mkfifo, i32, (const char *, u32)) \
    X(mmap, void *, (void *, u64, i32, i32, i32, i64)) \
    X(munmap, i32, (void *, u64)) \
    X(nanosleep, i32, (const Time *, Time *)) \
    X(open, i32, (const char *, i32, SIX, i64)) \
    X(openat, i32, (i32, const char *, i32, i64, i64, i64, i64, i64, i64)) \
    X(pipe, i32, (i32 *)) \
    X(poll, i32, (void *, u32, i32)) \
    X(pread, i64, (i32, void *, u64, i64)) \
    X(pthread_attr_destroy, i32, (void *)) \
    X(pthread_attr_init, i32, (void *)) \
    X(pthread_attr_setdetachstate, i32, (void *, i32)) \
    X(pthread_attr_setstacksize, i32, (void *, u64)) \
    X(pthread_cond_broadcast, i32, (void *)) \
    X(pthread_cond_destroy, i32, (void *)) \
    X(pthread_cond_init, i32, (void *, const void *)) \
    X(pthread_cond_timedwait_relative_np, i32, (void *, void *, const Time *)) \
    X(pthread_cond_wait, i32, (void *, void *)) \
    X(pthread_create, i32, (void **, const void *, void *(*)(void *), void *)) \
    X(pthread_exit, void, (void *)) \
    X(pthread_getname_np, i32, (void *, char *, u64)) \
    X(pthread_mutex_init, i32, (void *, const void *)) \
    X(pthread_mutex_lock, i32, (void *)) \
    X(pthread_mutex_unlock, i32, (void *)) \
    X(pthread_self, void *, (void)) \
    X(pthread_setname_np, i32, (const char *)) \
    X(pthread_sigmask, i32, (i32, const u32 *, u32 *)) \
    X(pthread_threadid_np, i32, (void *, u64 *)) \
    X(pwrite, i64, (i32, const void *, u64, i64)) \
    X(read, i64, (i32, void *, u64)) \
    X(readlinkat, i64, (i32, const char *, char *, u64)) \
    X(readv, i64, (i32, const void *, i32)) \
    X(recvfrom, i64, (i32, void *, u64, i32, void *, u32 *)) \
    X(recvmsg, i64, (i32, void *, i32)) \
    X(removexattr, i32, (const char *, const char *, i32)) \
    X(renameat, i32, (i32, const char *, i32, const char *)) \
    X(renameatx_np, i32, (i32, const char *, i32, const char *, u32)) \
    X(sched_yield, i32, (void)) \
    X(select, i32, (i32, void *, void *, void *, void *)) \
    X(sendmsg, i64, (i32, const void *, i32)) \
    X(sendto, i64, (i32, const void *, u64, i32, const void *, u32)) \
    X(setpriority, i32, (i32, u32, i32)) \
    X(setrlimit, i32, (i32, const u64 *)) \
    X(setsid, i32, (void)) \
    X(setsockopt, i32, (i32, i32, i32, const void *, u32)) \
    X(setxattr, i32, (const char *, const char *, const void *, u64, u32, i32)) \
    X(shutdown, i32, (i32, i32)) \
    X(signal, void *, (i32, void *)) \
    X(socket, i32, (i32, i32, i32)) \
    X(socketpair, i32, (i32, i32, i32, i32 *)) \
    X(statfs, i32, (const char *, void *)) \
    X(symlinkat, i32, (const char *, i32, const char *)) \
    X(sync, void, (void)) \
    X(sysconf, i64, (i32)) \
    X(sysctlbyname, i32, (const char *, void *, u64 *, void *, u64)) \
    X(tcgetattr, i32, (i32, void *)) \
    X(truncate, i32, (const char *, i64)) \
    X(umask, u16, (u32)) \
    X(uname, i32, (void *)) \
    X(unlinkat, i32, (i32, const char *, i32)) \
    X(utimensat, i32, (i32, const char *, const Time *, i32)) \
    X(write, i64, (i32, const void *, u64)) \
    X(writev, i64, (i32, const void *, i32)) \
    W(os_sync_wait_on_address, i32, (void *, u64, u64, u32)) \
    W(os_sync_wait_on_address_with_timeout, i32, (void *, u64, u64, u32, u32, u64)) \
    W(os_sync_wake_by_address_all, i32, (void *, u64, u32)) \
    W(os_sync_wake_by_address_any, i32, (void *, u64, u32))

typedef struct State State;

#define FIELD(name, kind, arguments) kind (*name) arguments;
typedef struct {
    State *state;
    u64 is_library;             /* Set by the linker. */
    FUNCTIONS(FIELD, FIELD)
} System;
