<h1 align="center">Rattle for Windows and Android</h1>
<p align="center"><b>Write a program in Rattle, get a native Windows <code>.exe</code> or an Android app.</b><br>
No runtime to install, no Linux layer, no DLLs of ours.</p>
<p align="center"><a href="https://qubitpage.com/downloads/rattle-windows/rattle-windows-kit.tar.xz">Download</a> · <a href="windows-kit/GUIDE.md">Windows guide</a> · <a href="android-kit/GUIDE.md">Android guide</a> · <a href="windows-kit/examples">Examples</a> · Test results: <a href="docs/windows/TESTS.md">Windows</a>, <a href="docs/android/TESTS.md">Android</a> · <a href="https://qubitpage.com/rattle-windows">qubitpage.com</a></p>

> [!IMPORTANT]
> **An unofficial fork of [anthropics/rattle](https://github.com/anthropics/rattle).** Anthropic's Rattle makes programs for x86-64 Linux only. This fork adds Windows, and Android and Linux on ARM64. It is not affiliated with or endorsed by Anthropic; please report problems with these ports [here](https://github.com/qubitpage/rattle-windows/issues), not to them. Anthropic's own README is in [README-ANTHROPIC.md](README-ANTHROPIC.md).

[Rattle](rattle/README.md) is Anthropic's Rust-like language, made for fast builds and for code that can be proved correct.

```rust
#![dialect(Rust)]
#![targets("x86_64-windows")]

use windows::gui::{self, Api};

fn main() {
    let api = Api::new();
    let window = api.open("Rattle on Windows", 640, 400);
    while let Some(events) = api.wait() {
        for event in events {
            if event.message == gui::WM_PAINT {
                api.paint(&window, |c| c.text(20, 20, 28, "Hello from Rattle", gui::rgb(20, 90, 100)));
            }
        }
    }
}
```

## Start

The compiler runs on x86-64 Linux or in WSL 2 on Windows. You don't have to build it:

```sh
curl -LO https://qubitpage.com/downloads/rattle-windows/rattle-windows-kit.tar.xz
tar xJf rattle-windows-kit.tar.xz && cd rattle-windows-kit
./build.sh examples/hello.rt      # hello.exe, a console program
./build.sh examples/notes.rt      # notes.exe, a notepad with Windows' own controls
```

Then read **[the Windows guide](windows-kit/GUIDE.md)**: your first program, files, networking, windows, calling any Windows function, giving the program to others.

For Android, with Google's SDK tools installed:

```sh
cd android
./build-apk.sh examples/tasks.rt com.example.tasks "My tasks"      # tasks.apk
adb install tasks.apk
```

**[The Android guide](android-kit/GUIDE.md)** explains it: the app's screens are pages that your Rattle program serves inside the app, or a console.

## What you can make with it

| | Example |
|---|---|
| Command-line tools | [`hello.rt`](windows-kit/examples/hello.rt), [`run_program.rt`](windows-kit/examples/run_program.rt) |
| Desktop apps | [`notes.rt`](windows-kit/examples/notes.rt), [`clicks.rt`](windows-kit/examples/clicks.rt) |
| Servers and network tools | [`web_server.rt`](windows-kit/examples/web_server.rt) |
| Programs that use HTTPS | [`https_get.rt`](windows-kit/examples/https_get.rt) |
| Anything in Windows' own API | [Calling any Windows function](windows-kit/GUIDE.md#calling-any-windows-function) |
| Android apps | [`tasks.rt`](android-kit/examples/tasks.rt), [`phone.rt`](android-kit/examples/phone.rt) |
| Programs for ARM64 Linux | the same sources, with `TARGET=aarch64-linux ./build.sh` |
| A product | [Carpathron Code Check](https://qubitpage.com/software/carpathron-code-check), written entirely in Rattle with this port |

## Where it runs

| Your program on | |
|---|---|
| **Windows, x86-64 with AVX2** (Intel Core from 2013 on, AMD Ryzen, or later) | **Supported.** Tested on Windows Server 2025 (the base of Windows 11 24H2) and Windows Server 2022 |
| Windows 10 and 11, x86-64 with AVX2 | Expected to work: the same functions of Windows. Not tested on a desktop edition yet |
| x86-64 without AVX2 | No. The program says so and ends |
| **Android 10 or later, 64-bit ARM** | **Supported, new in 0.2.** Tested on real phones: Google Pixel 3, 5, 6 and 11 Pro, Samsung Galaxy A25 and S26, Xiaomi 13 and Redmi Note 13+ (Android 10 to 17) |
| **Linux on ARM64** | **Supported, new in 0.2.** Tested on AWS Graviton3, and with memory pages of 4 and 16 KiB |
| Android in 32 bits, Android 9 or earlier | No |
| Windows on ARM | Not tested. The ARM64 target is for Linux and Android |
| macOS, iOS | Not yet |
| Linux, x86-64 with AVX2 | As in Anthropic's Rattle |
| 32-bit Windows | No |

## Does it really work?

We build **Anthropic's own test programs** twice from the same source, for Linux and for Windows, run both, and compare every byte of output and the exit status.

| | Windows Server 2025 | Windows Server 2022 |
|---|---|---|
| **Anthropic's 466 test programs, the same as on Linux** | **462** | **462** |
| The system layer's own checks | 83 of 83 | 83 of 83 |
| Examples and the guide's programs | all pass | all pass |
| A web server, 3,200 visits from 8 visitors at once | all answered | all answered |
| Threads, memory, files and TCP together, for a minute | about 4,000 rounds, no failure | about 4,000 rounds, no failure |

The 4 that differ do so because the systems do: 2 use Unix sockets, which Windows' port doesn't have, 1 prints the default time to live of packets, and 1 asks how Windows places memory.

[How we tested Windows, and how to repeat it →](docs/windows/TESTS.md)

On ARM64, the same 466 programs, compared in the same way:

| | AWS Graviton3 | 8 phones, Android 10 to 17 |
|---|---|---|
| **The same as on x86-64 Linux** | **466** | **466 on each** |
| Every instruction form that the translator knows, compared with a real x86-64 processor | 765,000 comparisons, all equal | the same, on each |
| Races between processors that ARM64 would show and x86-64 forbids | 0 in 357 million | 0 in 1,080 million |

![An app written in Rattle on eight phones, from Android 10 to 17](docs/android/phones.png)

[How we tested Android and ARM64, and how to repeat it →](docs/android/TESTS.md)

## What this fork changes

`git diff 3237c1496 --stat` lists every file. In short:

| | Anthropic's Rattle | This fork |
|---|---|---|
| Target | `x86_64-linux` | adds `x86_64-windows` ([`--target`, `#![targets(…)]`, `cfg`](rattle/compiler/resolve/src/collect/options.rt)) and `--target aarch64-linux`, which is Android's too |
| Executable | ELF | adds a PE32+ writer, with ASLR and DEP ([`pe.rt`](rattle/compiler/backend/link/src/pe.rt)) |
| Runtime | Linux system calls | adds one that carries the same calls out with documented functions of Windows ([`runtime_windows`](rattle/compiler/backend/runtime_windows)): memory, threads, locks, files, folders, pipes, time, sockets, DNS |
| ARM64 | — | adds [a translator](rattle/compiler/backend/arm64) from the compiler's x86-64 code to ARM64, function by function when linking, with ARM64's weaker memory order taken care of; [an ARM64 linker](rattle/compiler/backend/link/src/arm64.rt) (16 KiB pages); and the system calls of ARM64 Linux and Android |
| Android apps | — | [`android-kit`](android-kit): a script that makes a signed `.apk`, and the small host app that shows the program |
| Start | from Linux's stack | Windows' command line and environment, a check of the processor |
| Windows' API | — | the [`windows`](rattle/library/windows/src/lib.rt) crate: any function of any DLL, windows, messages, painting |
| Tests | Linux | adds [`tests/windows`](rattle/tests/windows) and [`tests/arm64`](rattle/tests/arm64): the comparisons with x86-64 Linux |

The language, the type checker, the optimizer, the standard library's code and all the proofs are Anthropic's, unchanged.

## What is not there

- **No proof covers Windows or ARM64.** Rattle's theorems are about x86-64 Linux processes. The Windows runtime and the ARM64 translator are tested, not verified, and their programs are built with `--unproved`.
- Linking C libraries, `-O3` for Windows and ARM64, `.aab` files for Google Play, and running the compiler on Windows without WSL.
- It has not been security audited. Like Rattle itself, it is a research preview.

More in the guides: [Windows](windows-kit/GUIDE.md#what-is-missing), [Android](android-kit/GUIDE.md#what-is-missing).

## Building the compiler yourself

The same as [Anthropic's](rattle/README.md#building-from-source): `cd rattle && ./bootstrap.sh build/rattle`, on x86-64 Linux with AVX2 and 32 GiB of memory; it takes hours. The assembly and C of the Windows runtime are already in it as bytes; [`asm/build.sh`](rattle/compiler/backend/runtime_windows/asm/build.sh) makes them again with mingw-w64, and [`arm64/asm/build.sh`](rattle/compiler/backend/arm64/asm/build.sh) those for ARM64.

## Credits

- **Rattle**, its compiler, libraries, proofs and AnTT: [Anthropic](https://github.com/anthropics/rattle), Copyright 2026 Anthropic PBC.
- **The research and the ports to Windows and ARM64**: [Qubitpage](https://qubitpage.com), by Mircea Silviu Rusu: the study of Rattle's compiler and runtime, the PE writer, the Windows runtime, the `windows` crate, the ARM64 translator and linker, the Android host app, the kit, the guides and the tests.

If you use this work, please link to this repository. [`CITATION.cff`](CITATION.cff) has the details.

## Licence

[Apache 2.0](LICENSE), as the original. [`NOTICE`](NOTICE) says what we changed.
