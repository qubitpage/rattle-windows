// Random calls, for `harness.exe fuzz SEED COUNT`. Two promises are watched: a call writes nothing outside the buffer that it
// was given (each ends at a page that can't be touched), and no name in which a program can see neither ".." nor a root or
// drive at its start leads out of the current folder.
static uint64_t dice; static unsigned roll(unsigned n) { dice ^= dice << 13; dice ^= dice >> 7; dice ^= dice << 17; return (unsigned)((dice >> 11) % n); }

static int leaves_visibly(const char *p) {          /* what a program sees that takes names apart at '/' */
    if (p[0] == '/' || p[0] == '\\' || (p[0] && p[1] == ':')) return 1;
    for (const char *a = p; ; ) {
        const char *e = strchr(a, '/'); size_t n = e ? (size_t)(e - a) : strlen(a);
        if (n == 2 && a[0] == '.' && a[1] == '.') return 1;
        if (!e) return 0;
        a = e + 1;
    }
}

static void tree(const wchar_t *folder, int depth, int *outside) {
    wchar_t pattern[600]; WIN32_FIND_DATAW f;
    swprintf(pattern, 600, L"%ls\\*", folder);
    HANDLE h = FindFirstFileW(pattern, &f); if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (!wcscmp(f.cFileName, L".") || !wcscmp(f.cFileName, L"..")) continue;
        if (depth == 0 && wcscmp(f.cFileName, L"in") && wcscmp(f.cFileName, L"secret")) { (*outside)++; printf("outside: %ls\n", f.cFileName); }
        if (depth == 0 && !wcscmp(f.cFileName, L"secret") && f.nFileSizeLow != 6) { (*outside)++; printf("secret has changed\n"); }
    } while (FindNextFileW(h, &f));
    FindClose(h);
}

static int fuzz(uint64_t seed, unsigned count) {
    dice = seed * 0x9e3779b97f4a7c15ull | 1; for (int i = 0; i < 20; i++) roll(2);
    wchar_t base[400]; GetTempPathW(300, base); swprintf(base + wcslen(base), 60, L"rattle-fuzz-%lu-%llu", GetCurrentProcessId(), seed);
    CreateDirectoryW(base, 0); SetCurrentDirectoryW(base);
    HANDLE h = CreateFileW(L"secret", GENERIC_WRITE, 0, 0, 2, 0, 0); DWORD put; WriteFile(h, "secret", 6, &put, 0); CloseHandle(h);
    CreateDirectoryW(L"in", 0); SetCurrentDirectoryW(L"in"); CreateDirectoryW(L"dir", 0);
    enum { ROOM = 1 << 17 };
    unsigned char *room = VirtualAlloc(0, ROOM + 4096, MEM_RESERVE, PAGE_NOACCESS);
    VirtualAlloc(room, ROOM, MEM_COMMIT, PAGE_READWRITE); unsigned char *end = room + ROOM;
    static const char *PIECES[] = {"..", "/", "\\", "/", ":", ".", "a", "dir", "secret", "in", "..", "$DATA", "C:", " ", "...", "\xc3\xa9", "//", "x", "*", "?", "\"", "\xff", "nul", "con"};
    static const int ASKED[] = {2, 3, 4, 7, 8, 20, 21};
    static const int SET[] = {2, 20, 21, 7};
    static const int ON_FILES[] = {0, 1, 3, 5, 8, 32, 74, 217};
    long long tried = 0, opened = 0, calls = 0;
    for (unsigned i = 0; i < count; i++) {
        /* Names. */
        char name[200] = ""; for (unsigned k = 1 + roll(7); k--; ) strcat(name, PIECES[roll(sizeof PIECES / sizeof *PIECES)]);
        if (!leaves_visibly(name)) {
            tried++;
            long long fd = SYS(257, -100, name, 0x42 | (roll(3) ? 0 : 0x20000), 0644, 0, 0);
            if (fd >= 0) { opened++; SYS(1, fd, "changed!", 8, 0, 0, 0); SYS(3, fd, 0, 0, 0, 0, 0); }
            switch (roll(5)) {
            case 0: SYS(83, name, 0755, 0, 0, 0, 0); break;
            case 1: SYS(82, "a", name, 0, 0, 0, 0); break;
            case 2: SYS(87, name, 0, 0, 0, 0, 0); break;
            case 3: SYS(76, name, 3, 0, 0, 0, 0); break;
            default: SYS(90, name, roll(2) ? 0644 : 0444, 0, 0, 0, 0);
            }
        }
        /* Sizes: each buffer ends where memory does, and is watched before its start. */
        unsigned size = roll(4) ? roll(400) : roll(70000); unsigned char *b = end - size;
        for (int k = 1; k <= 64; k++) b[-k] = 0xa5;
        static long long dir = -1, file = -1, sock = -1, hosts = -1; long long r = 0;
        if (dir < 0) { dir = SYS(257, -100, ".", 0x10000, 0, 0, 0); file = SYS(257, -100, "long", 0x42, 0644, 0, 0); SYS(1, file, room, 5000, 0, 0, 0); sock = SYS(41, 2, 2, 0, 0, 0, 0); hosts = SYS(257, -100, "/etc/hosts", 0, 0, 0, 0); }
        int which = roll(12), room_now = (int)size; calls++;
        switch (which) {
        case 0: r = SYS(79, b, size, 0, 0, 0, 0); break;
        case 1: r = SYS(217, dir, b, size, 0, 0, 0); if (r <= 0) { SYS(3, dir, 0, 0, 0, 0, 0); dir = SYS(257, -100, ".", 0x10000, 0, 0, 0); r = 0; } break;
        case 2: r = SYS(17, file, b, size, roll(6000), 0, 0); break;
        case 3: r = SYS(17, hosts, b, size, roll(3000), 0, 0); break;
        case 4: r = SYS(204, 0, size, b, 0, 0, 0); break;
        case 5: r = SYS(318, b, size, 0, 0, 0, 0); break;
        case 6: SYS(51, sock, b, &room_now, 0, 0, 0); break;
        case 7: SYS(55, sock, 1, ASKED[roll(7)], b, &room_now, 0); break;
        case 8: { long long v[2][2] = {{(long long)b, size / 2}, {(long long)b + size / 2, size - size / 2}}; r = SYS(295, file, v, 2, roll(6000), 0, 0); break; }
        case 9: { unsigned n = size / 8 > 1024 ? 1024 : size / 8; b = end - 8 * n; memset(b, 0, 8 * n); for (unsigned k = 0; k < n; k++) { *(int *)(b + 8 * k) = (int)roll(12) - 2; b[8 * k + 4] = roll(8); } SYS(7, b, n, 0, 0, 0, 0); size = 8 * n; break; }
        case 10: SYS(54, sock, 1, SET[roll(4)], b, size, 0); break;
        case 11: { int fd = (int)roll(5000) - 100; if (fd > 60 || fd < 0) SYS(ON_FILES[roll(8)], fd, end - 200, 100, 0, 0, 0); break; }
        }
        if (r > (long long)size && which != 0) { printf("FAIL call %d gave %lld for %u bytes\n", which, r, size); return 1; }
        if (which != 9 && which != 11) for (int k = 1; k <= 64; k++) if (b[-k] != 0xa5) { printf("FAIL call %d wrote %d before its buffer of %u\n", which, k, size); return 1; }
    }
    int outside = 0; wchar_t up[400]; swprintf(up, 400, L"%ls", base); tree(up, 0, &outside);
    printf("fuzz %llu: %lld names (%lld opened), %lld calls, %d changes outside the folder\n", seed, tried, opened, calls, outside);
    return outside != 0;
}
