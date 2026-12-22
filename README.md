<h1 align="center">Rattle for Windows</h1>
<p align="center"><b>Write a program in Rattle, get a native Windows <code>.exe</code>.</b><br>
One file, no runtime to install, no Linux layer, no DLLs of ours.</p>
<p align="center"><a href="https://qubitpage.com/downloads/rattle-windows/rattle-windows-kit.tar.xz">Download</a> · <a href="windows-kit/GUIDE.md">Guide</a> · <a href="windows-kit/examples">Examples</a> · <a href="docs/windows/TESTS.md">Test results</a> · <a href="https://qubitpage.com/rattle-windows">qubitpage.com</a></p>

> [!IMPORTANT]
> **An unofficial fork of [anthropics/rattle](https://github.com/anthropics/rattle).** Anthropic's Rattle makes programs for x86-64 Linux only. This fork adds Windows. It is not affiliated with or endorsed by Anthropic; please report problems with the Windows port [here](https://github.com/qubitpage/rattle-windows/issues), not to them. Anthropic's own README is in [README-ANTHROPIC.md](README-ANTHROPIC.md).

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

Then read **[the guide](windows-kit/GUIDE.md)**: your first program, files, networking, windows, calling any Windows function, giving the program to others.

## What you can make with it

| | Example |
|---|---|
| Command-line tools | [`hello.rt`](windows-kit/examples/hello.rt), [`run_program.rt`](windows-kit/examples/run_program.rt) |
| Desktop apps | [`notes.rt`](windows-kit/examples/notes.rt), [`clicks.rt`](windows-kit/examples/clicks.rt) |
| Servers and network tools | [`web_server.rt`](windows-kit/examples/web_server.rt) |
| Programs that use HTTPS | [`https_get.rt`](windows-kit/examples/https_get.rt) |
| Anything in Windows' own API | [Calling any Windows function](windows-kit/GUIDE.md#calling-any-windows-function) |
| A product | [Carpathron Code Check](https://qubitpage.com/software/carpathron-code-check), written entirely in Rattle with this port |

## Where it runs

| Your program on | |
|---|---|
| **Windows, x86-64 with AVX2** (Intel Core from 2013 on, AMD Ryzen, or later) | **Supported.** Tested on Windows Server 2025 (the base of Windows 11 24H2) and Windows Server 2022 |
| Windows 10 and 11, x86-64 with AVX2 | Expected to work: the same functions of Windows. Not tested on a desktop edition yet |
| x86-64 without AVX2 | No. The program says so and ends |
| Windows on ARM | Not tested. There is no native ARM64 target |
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

[How we tested, and how to repeat it →](docs/windows/TESTS.md)

## What this fork changes

`git diff 3237c1496 --stat` lists every file. In short:

| | Anthropic's Rattle | This fork |
|---|---|---|
| Target | `x86_64-linux` | adds `x86_64-windows` ([`--target`, `#![targets(…)]`, `cfg`](rattle/compiler/resolve/src/collect/options.rt)) |
| Executable | ELF | adds a PE32+ writer, with ASLR and DEP ([`pe.rt`](rattle/compiler/backend/link/src/pe.rt)) |
| Runtime | Linux system calls | adds one that carries the same calls out with documented functions of Windows ([`runtime_windows`](rattle/compiler/backend/runtime_windows)): memory, threads, locks, files, folders, pipes, time, sockets, DNS |
| Start | from Linux's stack | Windows' command line and environment, a check of the processor |
| Windows' API | — | the [`windows`](rattle/library/windows/src/lib.rt) crate: any function of any DLL, windows, messages, painting |
| Tests | Linux | adds [`tests/windows`](rattle/tests/windows) and the comparison with Linux |

The language, the type checker, the optimizer, the standard library's code and all the proofs are Anthropic's, unchanged.

## What is not there

- **No proof covers Windows.** Rattle's theorems are about Linux processes. The Windows runtime is assembly and C that we tested, not verified, and programs for Windows are built with `--unproved`.
- Linking C libraries, `-O3` for Windows, and running the compiler on Windows without WSL.
- It has not been security audited. Like Rattle itself, it is a research preview.

More in [the guide](windows-kit/GUIDE.md#what-is-missing).

## Building the compiler yourself

The same as [Anthropic's](rattle/README.md#building-from-source): `cd rattle && ./bootstrap.sh build/rattle`, on x86-64 Linux with AVX2 and 32 GiB of memory; it takes hours. The assembly and C of the Windows runtime are already in it as bytes; [`asm/build.sh`](rattle/compiler/backend/runtime_windows/asm/build.sh) makes them again with mingw-w64.

## Credits

- **Rattle**, its compiler, libraries, proofs and AnTT: [Anthropic](https://github.com/anthropics/rattle), Copyright 2026 Anthropic PBC.
- **The research and the Windows port**: [Qubitpage](https://qubitpage.com), by Mircea Silviu Rusu: the study of Rattle's compiler and runtime, the PE writer, the Windows runtime, the `windows` crate, the kit, the guide and the tests.

If you use this work, please link to this repository. [`CITATION.cff`](CITATION.cff) has the details.

## Licence

[Apache 2.0](LICENSE), as the original. [`NOTICE`](NOTICE) says what we changed.
