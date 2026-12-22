# What we tested on macOS

22 and 23 December 2026, on a Mac mini with an Apple M4 (10 cores, 16 KiB memory pages) and macOS 26.7.4, rented from Amazon. They are tests, not proofs; [what is proved](../proof/README.md) is on its own page. **iOS was not tested at all.**

## Anthropic's test programs

The same 466 programs as [for Windows](../windows/TESTS.md#anthropics-test-programs-on-both-systems) and [Android](../android/TESTS.md), made on Linux from the same sources. [`run.sh`](../../rattle/tests/arm64/run.sh) compares every byte of standard output and standard error, and the exit status, with what x86-64 Linux gave.

| | Without optimization | `-O3` |
|---|---|---|
| **The same as on Linux** | **464** | **464** |
| Different | the same 2 | the same 2 |

A panic is 101 on macOS, as on Windows, and a signal on Linux, which counts as the same; 50 of the programs end so.

| | Why it differs |
|---|---|
| `library/net/options` | It sends to a multicast group from a socket that is bound to 127.0.0.1. macOS refuses that ("Can't assign requested address"), and it refuses the same calls from a C program |
| `library/pointers/heap_rebuild` | It asks whether blocks of memory lie next to one another in the address space, as Linux places them. macOS places them with gaps. Its other results are the same |

## Every instruction

[`cases.py`](../../rattle/tests/arm64/instructions/cases.py) writes 43,960 pieces of code from all forms of instruction that the translator knows. With three seeds and 64 random states each, that is **8.4 million comparisons with a real x86-64 processor: all equal**.

## Memory order

[`ordering`](../../rattle/tests/arm64/ordering/main.rt), whose threads race on purpose: 0 forbidden results in 5,759 million races.

Each of the 592 functions of [`generate.py`](../../rattle/tests/arm64/threads/generate.py) with an atomic operation gives the right result, and four threads count to exactly 800,000 in one.

## Heavy use

A run of one hour of [`soak`](../../rattle/tests/windows/soak/src/main.rt), with files, sockets, memory and threads, is under way. Its result will be here.

## Files, network, apps

| | Result |
|---|---|
| [`everyday`](../../rattle/tests/windows/everyday/src/main.rt): files, folders, names with Romanian letters, a file of 3 MB, 8 threads, a map of 100,000 strings, 200 MB, the clock | all right |
| [`web_server.rt`](../../windows-kit/examples/web_server.rt), 200 visits at once | answers, and goes on |
| The signature that our linker writes, by `codesign --verify --strict` | valid |
| A program as a library ([`library.c`](../../rattle/tests/macos/library.c)), which is how an iOS app would hold it | runs, and gives its status back |
| `My tasks.app`, made by [`make-app.sh`](../../apple-kit/make-app.sh) from [`tasks.rt`](../../android-kit/examples/tasks.rt) | its window opens with the page; a task that [a test](../../rattle/tests/macos/window.m) adds as a person would is in the list |

## What we didn't test

- iPhone, iPad and the simulator.
- Other Macs, and versions of macOS before 26.7.
- An app signed with a certificate of Apple's, notarisation, and the App Store.
