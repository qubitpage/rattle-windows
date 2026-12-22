# Writing Windows programs in Rattle

This guide takes you from nothing to a Windows program with its own window. It assumes that you have seen some Rust: Rattle's Rust dialect reads almost the same. For the language itself, with its contracts and proofs, read [Anthropic's guide](https://github.com/qubitpage/rattle-windows/blob/main/rattle/docs/GUIDE.md).

- [What you need](#what-you-need)
- [The first program](#the-first-program)
- [What std does on Windows](#what-std-does-on-windows)
- [Networking](#networking)
- [A window](#a-window)
- [Calling any Windows function](#calling-any-windows-function)
- [C code and DLLs](#c-code-and-dlls)
- [Faster programs](#faster-programs)
- [Giving your program to others](#giving-your-program-to-others)
- [When something goes wrong](#when-something-goes-wrong)
- [What is missing](#what-is-missing)

## What you need

| To build | To run what you built |
|---|---|
| x86-64 Windows, or x86-64 Linux (WSL 2 too) | 64-bit Windows on an x86-64 processor |
| A processor with AVX2 | A processor with AVX2: Intel Core from 2013 on, AMD Ryzen, or later |
| The kit | Nothing else: no runtime, no DLLs of ours |

**On Windows**, unpack [`rattle-for-windows.zip`](https://qubitpage.com/downloads/rattle-windows/rattle-for-windows.zip) into a folder of yours, and open a terminal there. Nothing else is needed: no WSL, no Visual Studio.

```powershell
.\build examples\hello.rt      # makes hello.exe
.\hello Ana
```

**On Linux, or in WSL 2:**

```sh
curl -LO https://qubitpage.com/downloads/rattle-windows/rattle-windows-kit.tar.xz
tar xJf rattle-windows-kit.tar.xz
cd rattle-windows-kit
```

## The first program

Save this as `hi.rt`:

```rust
#![dialect(Rust)]
#![targets("x86_64-windows")]

fn main() {
    let name = std::env::args().nth(1).unwrap_or(String::from("world"));
    println!("Hello, {}!", name);
}
```

```sh
./build.sh hi.rt        # makes hi.exe
./hi.exe Ana            # WSL starts it as a Windows program
```

On Windows itself: `.\build hi.rt`, then `.\hi Ana`. In the rest of this guide, read `./build.sh` as `.\build`; its options are `-Level O3`, `-Dll` and `-Target`.

The two lines at the top matter:

- `#![dialect(Rust)]` chooses the dialect without contracts, where an overflow or a bad index panics, as in Rust.
- `#![targets(…)]` says where the program may run. With `"x86_64-linux"` in the list too, `TARGET=x86_64-linux ./build.sh hi.rt` makes a Linux program from the same source.

A program of several files works as in Rust: write `mod parts;` in `hi.rt`, and put the module in `parts.rt` next to it.

## What std does on Windows

| | |
|---|---|
| Files and folders | Read, write, append, seek, list, rename, delete, times, read-only |
| Links | `remove_dir_all` and `is_symlink` see links and junctions as links. std can't make one here |
| Paths | `C:/Users/ana/x.txt`, `C:\Users\ana\x.txt` and `notes.txt` all work. Paths that std gives **back**, such as `env::current_dir`, look like `/c/Users/ana`. Refused, because a program that checks names wouldn't see through them: a `..` beside a `\`, a `:` anywhere but after a drive, and devices such as `CON` |
| Console | UTF-8 in and out |
| Arguments, environment | Unicode |
| Time | `Instant`, `SystemTime`, `sleep` |
| Threads | Threads, scoped threads, mutexes, channels, atomics. A thread gets a 2 MiB stack; `thread::Builder::stack_size` changes that |
| Panics | The message goes to standard error, and the exit status is 101 |
| Names of hosts | From Windows' hosts file and the DNS servers that Windows uses |

## Networking

`std::net` has TCP, UDP and DNS for IPv4 and IPv6. This is a whole server:

```rust
use std::io::Write;
use std::net::TcpListener;

fn main() -> std::io::Result<()> {
    let listener = TcpListener::bind(("127.0.0.1", 8080))?;
    for stream in listener.incoming() {
        stream?.write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello")?;
    }
    Ok(())
}
```

[`web_server.rt`](examples/web_server.rt) adds a thread for each visitor. std has no TLS. For HTTPS, call Windows' own WinHTTP as [`https_get.rt`](examples/https_get.rt) does; it brings the certificates and the user's proxy.

## A window

The `windows` crate comes with the kit, and `build.sh` adds it to a program that uses it.

```rust
#![dialect(Rust)]
#![targets("x86_64-windows")]

use windows::gui::{self, Api};

fn main() {
    let api = Api::new();
    let window = api.open("My first window", 640, 400);
    let mut clicks = 0;
    while let Some(events) = api.wait() {
        for event in events {
            match event.message {
                gui::WM_LBUTTONDOWN => {
                    clicks += 1;
                    api.repaint(&window);
                }
                gui::WM_PAINT => api.paint(&window, |c| {
                    c.fill(0, 0, c.width, c.height, gui::rgb(255, 255, 255));
                    c.text(20, 20, 28, &format!("Clicks: {}", clicks), gui::rgb(20, 90, 100));
                }),
                _ => {}
            }
        }
    }
}
```

`api.wait()` waits for Windows' next message and gives the events that it caused. It gives `None` when the window has closed. A program with a window gets no console; `println!` then goes nowhere, unless its output is redirected.

When the user clicks the close button, Windows closes the window. To decide yourself, for example to ask about unsaved work, call `windows::keep_open(true)`, and on `gui::WM_CLOSE` call `api.close(&window)` when it should go.

For Windows' own buttons and text boxes, call `gui::use_modern_look()` first, then `api.control` and `api.place`; a click comes as `gui::WM_COMMAND` with the number that you gave the control. [`notes.rt`](examples/notes.rt) is a small notepad made this way. [Carpathron Code Check](https://qubitpage.com/software/carpathron-code-check) is a complete product made this way.

## Calling any Windows function

Load the DLL, find the function, call it. Microsoft's documentation has each function's DLL and arguments.

```rust
use windows::{Library, last_error, wide};

let kernel = Library::load("kernel32.dll").expect("kernel32.dll");
let ok = unsafe { kernel.get("Beep").call(&[880, 200]) } as u32 != 0;
if !ok {
    eprintln!("Windows error {}", last_error());
}
```

Every argument is a `usize`:

| Windows' type | What you pass |
|---|---|
| `DWORD`, `UINT`, `BOOL`, `HANDLE`, `SIZE_T` | the number `as usize` |
| a negative `int` | `-1i32 as usize` |
| `LPCWSTR` | keep `let t = wide("text");` alive during the call, and pass `t.as_ptr() as usize` |
| a pointer to a number that it fills in | `let mut n: [u32; 1] = [0];` and `n.as_mut_ptr() as usize` |
| a structure | an array of `u32` or `u64` laid out like it, and its pointer; see [`run_program.rt`](examples/run_program.rt) |
| `NULL` | `0` |
| `double` among the first four arguments | `x.to_bits() as usize` |

And the result:

- It is a `usize`. If Windows' function returns a `BOOL`, `int` or `DWORD`, take the low half first: `… as u32`. The upper half can hold anything.
- `windows::text(&buffer)` turns UTF-16 that a function gave you into a `String`.
- An object of COM is a pointer to a table of functions. Read an entry, make a `Function` of it with `Function::at`, and pass the object as the first argument.

These calls are `unsafe` for a reason: a wrong size or a pointer to something already dropped is a real memory fault, and the compiler can't see it.

## C code and DLLs

Declare the functions, and the compiler makes calls with Microsoft's convention: numbers, floats, structures by value, references, `Option<&T>`, slices as a pointer, and `extern "C"` functions of yours that C calls back.

```rust
unsafe extern "C" {
    fn EnumWindows(each: extern "C" fn(usize, &mut Vec<String>) -> i32, list: &mut Vec<String>) -> i32;
}
```

| To call | Build with |
|---|---|
| Your own C files | `C="numbers.c" ./build.sh app.rt`. It makes `app-c.dll` with mingw-w64, which goes beside `app.exe` |
| A DLL that you have | `DLLS=some.dll ./build.sh app.rt`, or a `.def` file with its list of functions |
| A DLL of Windows | `DLLS="user32.dll:EnumWindows,GetWindowTextW" ./build.sh app.rt` |
| On Windows itself | `.\build app.rt -Dll some.dll`, or `-Dll "user32.dll:EnumWindows,GetWindowTextW"`, with the quotes. For C files, make the DLL first with the C compiler that you use |

[`enum_windows.rt`](examples/enum_windows.rt) and [`with_c`](examples/with_c) are complete. The compiler takes the types that you declare on trust, so a wrong one is a real fault when it runs. A callback may only come on a thread that Rattle started; on any other the program ends. Windows starts such a program only when it finds the DLL and the function.

## Faster programs

`LEVEL=-O3 ./build.sh app.rt`, or `.\build app.rt -Level O3`, runs the whole optimizer. It takes some seconds more, so use it for what you give to others.

## Giving your program to others

- **The file is all of it.** Copy the `.exe`; it needs no installer.
- **Unsigned programs.** Windows SmartScreen warns about a new `.exe` that isn't signed. Sign it with `signtool`, or publish it in the Microsoft Store.
- **Microsoft Store.** Put the `.exe` in an MSIX package with an `AppxManifest.xml` and pictures (`makeappx pack`). That is how we package our own app.
- **Icon.** The compiler doesn't put an icon in the `.exe` yet. In an MSIX package, the pictures of the package are used. For the window itself, send `WM_SETICON`.
- **Old processors.** On one without AVX2, the program says so and ends.

## When something goes wrong

| You see | Because |
|---|---|
| `this Windows has no function X` | The name is wrong, is in another DLL, or lacks its `W` ending |
| exit status 101 | A panic; the message is on standard error. From PowerShell: `.\app.exe 2> error.txt` |
| exit status -1073741819 (0xC0000005) | A memory fault, usually a wrong pointer or size in an `unsafe` call |
| exit status -2147483645 (0x80000003) | The stack overflowed, or `process::abort` was called |
| PowerShell doesn't wait for a program with windows | That is how Windows treats them: `Start-Process app.exe -Wait` |
| `Address already in use` | Another program listens at that port |

## What is missing

- **Proofs of the last steps.** The kit builds with `--unproved`. [What is proved, and what isn't](https://github.com/qubitpage/rattle-windows/blob/main/docs/proof/README.md).
- **An audit by others.** We made [our own security review](https://github.com/qubitpage/rattle-windows/blob/main/docs/security/REVIEW.md), and say in it what we found.
- C in the `.exe` itself: it comes in a DLL.
- Making links, Unix sockets, changing a file's owner, and paths longer than 260 characters.
