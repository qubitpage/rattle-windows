# What we tested on Windows

Results of version 0.3.0, 22 December 2026, on Windows Server 2025 (10.0.26100) and Windows Server 2022 (10.0.20348), each with 4 virtual processors (Intel Xeon Platinum 8375C) and 8 GB of memory. They are tests, not proofs.

## Anthropic's test programs, on both systems

[`conformance.sh`](../../rattle/tests/windows/conformance.sh) takes every program with a `main` in Rattle's own `tests/library`, `tests/first_programs`, `tests/language`, `tests/dialect` and `tests/panic`, and builds it twice from the same source: for Linux and for Windows. [`compare.ps1`](../../rattle/tests/windows/compare.ps1) runs them on Windows, once built without optimization and once with `-O3`, and compares each with what Linux gave: every byte of standard output, and the exit status. A panic is 101 on Windows and a signal on Linux, which counts as the same, and so does an abort.

| | Windows Server 2025 | Windows Server 2022 |
|---|---|---|
| Programs built, without optimization and with `-O3` | 466 of 466 | the same files |
| The same as on Linux, without optimization | **462** | **462** |
| The same as on Linux, with `-O3` | **462** | **462** |
| Different | the same 4 | the same 4 |

41 more files with a `main` aren't programs that std alone can build (they need another crate or are meant to fail), so neither system has them.

The ones that differ, and why:

| Program | Difference |
|---|---|
| `library/net/sockets`, `library/net/threads` | Their last part uses Unix sockets, which this port doesn't have. Everything about TCP and UDP before it is the same |
| `library/net/options` | Windows' default time to live is 128, and Linux' is 64 |
| `library/pointers/heap/rebuild` | It asks whether blocks lie next to each other in the address space. Windows places them otherwise; the data are right |

## The system layer

[`harness.c`](../../rattle/compiler/backend/runtime_windows/asm/test/harness.c) calls the layer that carries out Linux' system calls directly, with no Rattle code around it: 83 checks of memory, threads, waiting, files, folders, pipes, sockets, names, the console, windows and calls with floating-point arguments. All pass on both systems.

`harness.exe fuzz` makes calls at random, with buffers that end at a page nobody may touch and with names meant to lead out of a folder. 240,000 calls and 179,859 names on each system: nothing was written outside a buffer, and nothing changed outside the folder. See [the security review](../security/REVIEW.md).

## C libraries

120 C functions with random types, in a DLL built with GCC, each called from Rattle and each calling back into Rattle, with structs, floats, `__int128` and four threads: 0 wrong on both systems.

## The compiler on Windows itself

[`kit.ps1`](../../rattle/tests/windows/kit.ps1) unpacks the kit into a folder with a space in its name and builds there: the examples, a program with `-O3`, one with `-Dll`, one of two files, and one for ARM64. All work on both systems. Then it builds the 466 programs: **all 466 are the same, byte for byte, as those that the compiler for Linux makes**.

## Examples, and heavy use

[`examples.ps1`](../../rattle/tests/windows/examples.ps1) runs the kit's examples, the guide's programs and [`soak`](../../rattle/tests/windows/soak/src/main.rt).

| Check | Result on both |
|---|---|
| Arguments with spaces and Romanian letters | right |
| Files, folders, time, threads, maps, 200 MB of memory (`everyday`, 17 checks) | all pass |
| A panic; an exit status | 101; kept |
| Starting another program and getting its status | right |
| HTTPS to example.com; to a site whose certificate has expired | status 200; refused |
| The web server: 2,000 visits in a row, then 3,200 from 8 visitors at once | all answered; about 100 MB reserved, and it doesn't grow |
| `clicks`: a window that clicks itself 3 times | 3 clicks seen |
| `notes`: typing, saving, and the question before it closes with changes | right |
| `with_c`: a DLL in C that calls back; `enum_windows`: Windows calls back | right |
| `paths`: names with `..\`, streams, links and junctions | none leads out of the folder |
| `soak`, 60 seconds | 7,347 rounds on 2025 and 7,165 on 2022, no failure |
| `soak`, one hour, on 2022 (version 0.1.0) | 239,437 rounds, no failure; between 464 and 549 MB in use |

`soak` runs six threads that allocate, fill maps, write and read files, echo data over TCP and start threads, and checks every result. Its memory goes up and down with the random sizes that it asks for: on Linux it was between 169 and 206 MB in 25 minutes. Windows counts what a program sets aside, and Linux what it has touched.

## The compiler

Its bootstrap builds it with itself until the result repeats: stages 4 and 5 are equal byte for byte. All 306 checks of Anthropic's proofs of the compiler pass with our changes (see [What is proved](../proof/README.md)). For Linux, the executables of Rattle's `cat`, `exprc` and `zlib` tests were the same byte for byte as the original compiler's when we added the target, and their 8 tests passed.

## What we didn't test

- Windows 10 and 11 desktop editions, and Windows on ARM.
- Days of continuous use: an hour is the longest.
- Rattle's tests that need Linux (`tests/programs/linux`).

What a proof covers and what not is in [What is proved](../proof/README.md).

## Repeat it

```sh
# on Linux or in WSL 2, with the kit unpacked
bash rattle/tests/windows/conformance.sh ~/rattle-windows-kit ~/conformance
```

```powershell
# on Windows, with that folder copied to C:\conformance
powershell -File compare.ps1 -Folder C:\conformance\win
```
