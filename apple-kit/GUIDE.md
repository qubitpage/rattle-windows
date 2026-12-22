# Writing Mac apps in Rattle

From a Rattle source file to a program or an app for a Mac with an Apple processor. **This is a preview.** The compiler runs on x86-64 Linux, in WSL 2 or on Windows, and makes the Mac's file there, signed so that a Mac runs it. Only `make-app.sh`, which wraps a program into an `.app`, needs a Mac.

**iPhone and iPad:** the same is written for them, and has never run on one, or in the simulator. See [iPhone and iPad](#iphone-and-ipad).

## A program for the terminal

In the kit's folder, on Linux or in WSL 2:

```sh
TARGET=aarch64-macos ./build.sh examples/hello.rt      # hello
```

Copy `hello` to the Mac and run it: `chmod +x hello && ./hello Ana`. A file that came by a browser or by mail is held back by macOS until you allow it: `xattr -d com.apple.quarantine hello`.

`LEVEL=-O3` makes faster code, as for the other systems. The two first lines are the same as in any program; the target takes crates for `x86_64-linux`, whose system calls it carries out with macOS' own functions:

```rust
#![dialect(Rust)]
#![targets("x86_64-linux")]
```

`cfg(target_os = "linux")` is therefore true on macOS too.

## An app with a window

```sh
# On Linux, WSL 2 or Windows
TARGET=aarch64-macos ./build.sh android/examples/tasks.rt tasks
# On the Mac, which needs only Apple's command line tools (xcode-select --install)
./apple/make-app.sh macos tasks com.example.tasks "My tasks"
open "My tasks.app"
```

[`tasks.rt`](../android-kit/examples/tasks.rt) is the same source as for Android: a complete app whose screens are pages that it serves to itself. A program whose first line of output is `http://127.0.0.1:PORT/...` gets a window with that page; any other gets a console with a line to type input. The host app is one file, [`macos.m`](host/macos.m), if you want to change it. [The Android guide](../android-kit/GUIDE.md#an-app-with-its-own-screens) explains the pattern, and why to keep the key in the address.

## What std does on macOS

| | |
|---|---|
| Files, folders, links, permissions | As on Linux |
| Network | TCP, UDP, Unix sockets and names |
| Threads, locks, channels, atomics, time | As on Linux |
| A panic | The message goes to standard error, and the exit status is 101 |
| Starting other programs | Rattle's std has no `Command` yet, on any system |

A system call of Linux that has no counterpart gives the error `ENOSYS` (Function not implemented). The system calls themselves go through `libSystem`, Apple's own library, never directly to the kernel.

## Giving it to others

Without a certificate of Apple's, other Macs refuse an app that was downloaded until its user allows it in System Settings, Privacy & Security. With one, from Apple's paid developer program:

```sh
SIGN="Developer ID Application: You (TEAM)" VERSION=1.0 CODE=1 ICON=icon.png ./apple/make-app.sh macos tasks com.you.app "Your app"
```

and then Apple's `notarytool`. We haven't put an app through that ourselves.

## iPhone and iPad

`TARGET=aarch64-ios` and `aarch64-ios-simulator` make a library, which `make-app.sh ios` and `ios-simulator` put in an app with [`ios.m`](host/ios.m). That needs Xcode on a Mac. The library is the same code as the one for macOS, which works there; the app around it was only read, not compiled. **Treat it as a draft.**

## What is missing

- Macs with Intel processors.
- C code in Mac programs.
- **Proofs of the last steps.** [What is proved](../docs/proof/README.md) covers the program's code in the finished file. The system layer for macOS is tested only.
