/* Copyright 2026 Qubitpage
 * SPDX-License-Identifier: Apache-2.0
 *
 * run CASES OUT [STATES [digest]]: runs each case with many register and memory contents, the same on every processor, and
 * writes what each leaves. compare.py then compares the files of an x86-64 and of an ARM64 processor. With `digest` it
 * writes one number for each case, made after every NaN is turned into the same one, so that the files have to be equal. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef struct { uint64_t r[16]; uint64_t x[16][2]; } State;    /* by x86's numbers */
#ifndef PLACE
#define PLACE 0x5a5a000000      /* macOS keeps that for itself, so there both runs need -DPLACE=0x7a5a000000 */
#endif
static uint8_t *buffer;     /* at the same address everywhere */
static uint8_t area[8192] __attribute__((aligned(64)));
State state; void *target; void *saved; void *stack_top = area + 8000;
void run(void);

#ifdef __x86_64__
__asm__(".globl run\nrun:\n push %rbx; push %rbp; push %r12; push %r13; push %r14; push %r15; push %rax\n"
  " lea state(%rip),%rax\n"
  " movdqu 128(%rax),%xmm0\n"
  " movdqu 144(%rax),%xmm1\n"
  " movdqu 160(%rax),%xmm2\n"
  " movdqu 176(%rax),%xmm3\n"
  " movdqu 192(%rax),%xmm4\n"
  " movdqu 208(%rax),%xmm5\n"
  " movdqu 224(%rax),%xmm6\n"
  " movdqu 240(%rax),%xmm7\n"
  " movdqu 256(%rax),%xmm8\n"
  " movdqu 272(%rax),%xmm9\n"
  " movdqu 288(%rax),%xmm10\n"
  " movdqu 304(%rax),%xmm11\n"
  " movdqu 320(%rax),%xmm12\n"
  " movdqu 336(%rax),%xmm13\n"
  " movdqu 352(%rax),%xmm14\n"
  " movdqu 368(%rax),%xmm15\n"
  " mov 8(%rax),%rcx; mov 16(%rax),%rdx; mov 24(%rax),%rbx; mov 40(%rax),%rbp; mov 48(%rax),%rsi; mov 56(%rax),%rdi; mov 64(%rax),%r8; mov 72(%rax),%r9; mov 80(%rax),%r10; mov 88(%rax),%r11; mov 96(%rax),%r12; mov 104(%rax),%r13; mov 112(%rax),%r14; mov 120(%rax),%r15; mov (%rax),%rax\n"
  " call *target(%rip)\n mov %rax,state(%rip)\n lea state(%rip),%rax\n"
  " mov %rcx,8(%rax); mov %rdx,16(%rax); mov %rbx,24(%rax); mov %rbp,40(%rax); mov %rsi,48(%rax); mov %rdi,56(%rax); mov %r8,64(%rax); mov %r9,72(%rax); mov %r10,80(%rax); mov %r11,88(%rax); mov %r12,96(%rax); mov %r13,104(%rax); mov %r14,112(%rax); mov %r15,120(%rax)\n"
  " movdqu %xmm0,128(%rax)\n"
  " movdqu %xmm1,144(%rax)\n"
  " movdqu %xmm2,160(%rax)\n"
  " movdqu %xmm3,176(%rax)\n"
  " movdqu %xmm4,192(%rax)\n"
  " movdqu %xmm5,208(%rax)\n"
  " movdqu %xmm6,224(%rax)\n"
  " movdqu %xmm7,240(%rax)\n"
  " movdqu %xmm8,256(%rax)\n"
  " movdqu %xmm9,272(%rax)\n"
  " movdqu %xmm10,288(%rax)\n"
  " movdqu %xmm11,304(%rax)\n"
  " movdqu %xmm12,320(%rax)\n"
  " movdqu %xmm13,336(%rax)\n"
  " movdqu %xmm14,352(%rax)\n"
  " movdqu %xmm15,368(%rax)\n"
  " vzeroupper\n pop %rax; pop %r15; pop %r14; pop %r13; pop %r12; pop %rbp; pop %rbx; ret\n");
#else
#ifdef __APPLE__
#include <libkern/OSCacheControl.h>
#include <pthread.h>
#define ADDRESS(r, name) " adrp " r ",_" name "@PAGE\n add " r "," r ",_" name "@PAGEOFF\n"
#define RUN "_run"
#else
#define ADDRESS(r, name) " adrp " r "," name "\n add " r "," r ",:lo12:" name "\n"
#define RUN "run"
#endif
#define REGS(op) \
  " " op " x0,[x9]\n " op " x1,[x9,8]\n " op " x2,[x9,16]\n " op " x19,[x9,24]\n " op " x29,[x9,40]\n " op " x3,[x9,48]\n " op " x4,[x9,56]\n " op " x5,[x9,64]\n" \
  " " op " x6,[x9,72]\n " op " x7,[x9,80]\n " op " x8,[x9,88]\n " op " x20,[x9,96]\n " op " x21,[x9,104]\n " op " x22,[x9,112]\n " op " x23,[x9,120]\n" \
  " " op " q0,[x9,128]\n " op " q1,[x9,144]\n " op " q2,[x9,160]\n " op " q3,[x9,176]\n" \
  " " op " q4,[x9,192]\n " op " q5,[x9,208]\n " op " q6,[x9,224]\n " op " q7,[x9,240]\n" \
  " " op " q8,[x9,256]\n " op " q9,[x9,272]\n " op " q10,[x9,288]\n " op " q11,[x9,304]\n" \
  " " op " q12,[x9,320]\n " op " q13,[x9,336]\n " op " q14,[x9,352]\n " op " q15,[x9,368]\n"
__asm__(".globl " RUN "\n" RUN ":\n stp x29,x30,[sp,-160]!\n stp d8,d9,[sp,96]\n stp d10,d11,[sp,112]\n stp d12,d13,[sp,128]\n stp d14,d15,[sp,144]\n stp x19,x20,[sp,16]\n stp x21,x22,[sp,32]\n stp x23,x24,[sp,48]\n stp x25,x26,[sp,64]\n stp x27,x28,[sp,80]\n"
  " " ADDRESS("x9", "stack_top") " ldr x28,[x9]\n adr x10,1f\n str x10,[x28,-8]!\n " ADDRESS("x9", "target") " ldr x16,[x9]\n" ADDRESS("x9", "state") "" REGS("ldr")
  " br x16\n1: " ADDRESS("x9", "state") "" REGS("str")
  " ldp x19,x20,[sp,16]\n ldp x21,x22,[sp,32]\n ldp x23,x24,[sp,48]\n ldp x25,x26,[sp,64]\n ldp x27,x28,[sp,80]\n ldp d8,d9,[sp,96]\n ldp d10,d11,[sp,112]\n ldp d12,d13,[sp,128]\n ldp d14,d15,[sp,144]\n ldp x29,x30,[sp],160\n ret\n");
#endif

static uint64_t seed;
static uint64_t next(void) { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; return seed * 2685821657736338717ull; }
static const uint64_t EDGES[] = {0, 1, 2, 3, 63, 64, 127, 128, 255, 256, 32767, 32768, 65535, 65536, 0x7fffffff, 0x80000000, 0xffffffff, 0x100000000,
    0x7fffffffffffffff, 0x8000000000000000, 0x8000000000000001, -1ull, -2ull, -128ull, -129ull, -32768ull, -0x80000000ull, -0x80000001ull};
static double real(int single) {
    static const double D[] = {0.0, -0.0, 1.0, -1.0, 0.5, -0.5, 1.5, 2.5, -2.5, 3.5, 1e300, -1e300, 1e-310, 5e-324, 9.2233720368547748e18, -9.2233720368547758e18,
        9.2233720368547758e18, 1.8446744073709552e19, 4503599627370497.5, 0.1, 1.0 / 0.0, -1.0 / 0.0, 0.0 / 0.0, 123456789.75, -7.999999999, 3.4e38, 1.2e-38, 2147483647.0, 16777217.0};
    uint64_t k = next() % 64; (void)single;
    if (k < sizeof D / sizeof *D) return D[k];
    if (k < 48) return (double)(int64_t)(next() >> next() % 64) / (double)(1 + next() % 1000);
    union { uint64_t u; double d; } v = {next()}; return v.d;
}

static uint64_t mix(uint64_t h, const void *p, size_t n) { const uint8_t *b = p; while (n--) h = (h ^ *b++) * 1099511628211ull; return h; }
static uint32_t one_single(uint32_t v) { return (v & 0x7fffffff) > 0x7f800000 ? 0x7fc00000 : v; }
static uint64_t one_double(uint64_t v) { return (v & ~0ull >> 1) > 0x7ff0ull << 48 ? 0x7ff8ull << 48 : v; }
static uint64_t singles(uint64_t v) { return one_single((uint32_t)v) | (uint64_t)one_single((uint32_t)(v >> 32)) << 32; }

/* Leaves of the xmm registers what counts, by the first letter of a case's name (see cases.py). */
static void judge(char kind) {
    if (kind == 'w') state.x[15][0] = state.x[15][1] = 0;
    for (int k = 0; k < 16; k++) {
        uint64_t *v = state.x[k];
        switch (kind) {
        case 's': case 'e': v[0] = one_single((uint32_t)v[0]); v[1] = 0; break;
        case 'd': case 't': v[0] = one_double(v[0]); v[1] = 0; break;
        case 'S': case 'E': v[0] = singles(v[0]); v[1] = singles(v[1]); break;
        case 'D': case 'T': v[0] = one_double(v[0]); v[1] = one_double(v[1]); break;
        }
    }
}

/* What a register holds at first. */
static uint64_t half(char kind) {
    union { double d; uint64_t u; float f[2]; uint32_t w[2]; uint8_t b[8]; } v; uint64_t p;
    switch (kind) {
    case 's': case 'S': case 't': case 'T': v.f[0] = (float)real(1); v.f[1] = (float)real(1); return v.u;
    case 'd': case 'D': case 'e': case 'E': v.d = real(0); return v.u;
    }
    p = next() % 6;
    if (p == 0) return EDGES[next() % (sizeof EDGES / 8)];
    if (p == 1) return next() % 70;
    if (p == 2) { v.w[0] = next() % 40; v.w[1] = next() % 40; return v.u; }
    if (p == 3) { for (int k = 0; k < 8; k++) v.b[k] = next() % 24 + (next() % 8 == 0) * 128; return v.u; }
    return next();
}

int main(int n, char **a) {
    int digests = n > 4;
    FILE *f = fopen(a[1], "rb"), *o = fopen(a[2], "wb"); int states = n > 3 ? atoi(a[3]) : 64;
    uint32_t count, size, length; if (!f || !o || fread(&count, 4, 1, f) != 1) return 1;
    /* All the code goes into a file first, as Android lets no memory be written and run. */
    char name[256], path[512]; static uint8_t code[65536]; uint32_t *starts = calloc(count, 4), end = 0;
    snprintf(path, sizeof path, "%s.code", a[2]); int file = open(path, O_RDWR | O_CREAT | O_TRUNC, 0700);
    for (uint32_t c = 0; c < count; c++) {
        if (fread(&size, 4, 1, f) != 1 || size > sizeof code || (size && fread(code, size, 1, f) != 1) || fread(&length, 4, 1, f) != 1 || length > 63 || fread(name, length, 1, f) != 1) return 3;
        starts[c] = end; if (pwrite(file, code, size, end) != (ssize_t)size) return 5;
        end = (end + size + 63) & ~63u;
    }
    if (ftruncate(file, end + 64)) return 5;
#ifdef __APPLE__   /* macOS runs no code from a file that isn't signed, but lets a program make its own */
    uint8_t *page = mmap(0, end + 64, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS | MAP_JIT, -1, 0);
    if (page != MAP_FAILED) { uint8_t *all = malloc(end + 64); if (!all || pread(file, all, end + 64, 0) != (ssize_t)end + 64) return 5; pthread_jit_write_protect_np(0); memcpy(page, all, end + 64); pthread_jit_write_protect_np(1); sys_icache_invalidate(page, end + 64); }
#else
    uint8_t *page = mmap(0, end + 64, PROT_READ | PROT_EXEC, MAP_PRIVATE, file, 0);
#endif
    unlink(path); fseek(f, 4, SEEK_SET);
    buffer = mmap((void *)PLACE, 16384, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0);
    if (page == MAP_FAILED || buffer == MAP_FAILED) { perror("mmap"); return 2; }
    for (uint32_t c = 0; c < count; c++) {
        if (fread(&size, 4, 1, f) != 1 || fseek(f, size, SEEK_CUR)) return 3;
        if (fread(&length, 4, 1, f) != 1 || length > 63 || fread(name, length, 1, f) != 1) return 4;
        name[length] = 0; target = page + starts[c];
        char kind = name[0];
        uint64_t digest = 14695981039346656037ull;
        for (int s = 0; s < states && size; s++) {
            seed = 0x9e3779b97f4a7c15ull * (c * 1000ull + s + 1);
            for (int k = 0; k < 16; k++) { uint64_t p = next() % 4; state.r[k] = p == 0 ? EDGES[next() % (sizeof EDGES / 8)] : p == 1 ? next() >> next() % 64 : next(); }
            if (next() % 4 == 0) { uint64_t to = next() % 16, from = next() % 16; state.r[to] = state.r[from]; }
            for (int k = 0; k < 32; k++) state.x[k / 2][k % 2] = half(kind);
            if (next() % 4 == 0) { uint64_t to = next() % 16, from = next() % 16; if (to != from) memcpy(state.x[to], state.x[from], 16); }
            for (int k = 0; k < 4096; k += 8) { uint64_t v = next() % 8 ? next() : EDGES[next() % (sizeof EDGES / 8)]; memcpy(buffer + k, &v, 8); }
            state.r[3] = (uint64_t)(buffer + 2048); state.r[5] = (uint64_t)(buffer + 2048); state.r[4] = 0;
            run();
            judge(kind);
            if (digests) {
                digest = mix(mix(digest, &state, sizeof state), buffer, 4096);
                continue;
            }
            fwrite(&state, sizeof state, 1, o);
            uint64_t hash = 14695981039346656037ull; for (int k = 0; k < 4096; k++) hash = (hash ^ buffer[k]) * 1099511628211ull;
            fwrite(&hash, 8, 1, o);
        }
        if (digests) fwrite(&digest, 8, 1, o);
    }
    fclose(o); printf("%u cases, %d states each\n", count, states); return 0;
}
