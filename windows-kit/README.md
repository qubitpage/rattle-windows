# Rattle for Windows: the kit

A ready-built compiler. It runs on **x86-64 Linux with AVX2, or in WSL 2 on Windows**, and makes native Windows programs.

```sh
./build.sh examples/hello.rt      # hello.exe: a console program
./build.sh examples/notes.rt      # notes.exe: a small notepad
```

In WSL 2 you can start the result right away: `./hello.exe`. **[GUIDE.md](GUIDE.md) explains the rest.**

| | |
|---|---|
| `rattle` | The compiler (a Linux program), built from [this repository](https://github.com/qubitpage/rattle-windows) |
| `lib/` | The compiled standard library |
| `windows/` | The `windows` crate |
| `examples/` | Seven programs that we ran on Windows |
| `build.sh` | Builds one program |

The kit builds with `--unproved`: **no proof is checked, and nothing here is formally verified for Windows.**

Rattle is Anthropic's, and this port is Qubitpage's; it is unofficial and not endorsed by Anthropic. Licence: Apache 2.0 (`LICENSE`, `NOTICE`).
