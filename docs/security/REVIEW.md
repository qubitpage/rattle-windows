# Our own security review

**This is not an independent audit.** The people who wrote the ports read them again looking for ways to break them, ran the checks below, and fixed what they found. Nobody from outside has reviewed them. Rattle itself says of itself that it is a research preview. Decide with that in mind whether to put a program made with it where strangers can reach it.

22 December 2026, for version 0.3.0. Report a problem privately with [GitHub's form](https://github.com/qubitpage/rattle-windows/security/advisories/new), or to contact@qubitpage.com.

## What was looked at

| Part | What could go wrong |
|---|---|
| The Windows system layer (`runtime_windows/asm`, C and assembly) | It is `unsafe` code under every Windows program: a wrong bound or a race there breaks what the language promises |
| The meaning of file names on Windows | A program that was careful on Linux may be led out of its folder |
| The ARM64 system layer and the translator (`backend/arm64`) | A wrong translation is a wrong program |
| Calls between Rattle and C (`backend/abi/ffi`) | Wrong registers, stacks or threads |
| The writers of `.exe` and ELF files, and the reader of DLLs' lists of names | Memory that is both writable and executable; a crash on a broken file |
| The Android host app | Other apps and other sites reaching the program's pages |

## What was found and fixed in 0.3.0

These are in 0.2.0 and earlier. **Programs built with those should be built again.**

| | On Windows, a program could… | Now |
|---|---|---|
| **1** | …**delete files outside a folder with `remove_dir_all`**, if the folder had a junction or a link to another. `is_symlink()` always said no, and `O_NOFOLLOW` was ignored | Links and junctions are seen as links. `remove_dir_all` removes the link and leaves what it leads to |
| **2** | …be led out of its folder by a name such as `x\..\..\secret`. std takes names apart at `/` only, so a program that refuses `..` in a visitor's request didn't see it | A `..` beside a `\` is refused with an error. A `..` between `/`, which programs do see, works as before |
| **3** | …read or write a file's hidden stream with a name such as `file.txt:more` | A `:` anywhere but after a drive's letter is refused |
| **4** | …contact another computer through a name such as `//server/share`, which on Linux is just `/server/share` | It is taken as on Linux. `\\server\share`, written the Windows way, still works |
| **5** | …wait forever on a name such as `CON` or `COM1`, which Windows takes for a device in any folder | Refused |
| **6** | …load a DLL that someone put beside it in place of Windows' own (`iphlpapi.dll` when it looked up a name, and all that `windows::Library::load` was asked for) | Windows' own folder comes first |
| **7** | …lose an open file, if two threads made the program's very first file call at the same moment | One of the two wins, and both use it |
| **8** | …write past its first stack at the start, if its arguments and environment filled a megabyte to the byte | They are cut off there |
| **9** | …return at once from a wait of some hundred million years or more, which some programs use for "forever" | It waits |
| **10** | …let Windows read up to two bytes past a socket option that is shorter than Windows expects. We found this when the random calls below ran on real Windows | The option is copied first, and one that is too short is refused |

## What was run

- **Random calls to the Windows system layer** (`harness.exe fuzz SEED COUNT`). Each buffer ends at a page that can't be touched, and its start is watched. Names are made at random of `..`, `/`, `\`, `:`, drives, devices and letters, and all that a program couldn't see through are opened, renamed, deleted and made into folders. 169,000 calls and about 127,000 names in seven runs: nothing was written outside a buffer, and nothing changed outside the folder. That was under Wine. Then 240,000 calls more on each of Windows Server 2022 and 2025, after number 10 above was fixed: again nothing.
- **The same with the layer of 0.2.0**, to see whether the test sees anything: 22 and 29 changes outside the folder in two runs of 40,000.
- **The translator**: random instructions compared with a real processor, and [proofs with Z3](../proof/README.md) of each piece and of finished files.
- **Calls between Rattle and C**: 100 to 120 functions at a time with random types, in both directions, with callbacks and four threads, for x86-64 Linux, ARM64 and Windows.
- **150 broken DLLs** given to the compiler: it refused or accepted each, and none crashed it.
- **What is in the files**: no part of an `.exe` or an ELF file is both writable and executable; an `.exe` is made for ASLR with 64 bits and for DEP.

## What you should know

- **The proofs cover the ports only in part.** See [what is proved](../proof/README.md).
- **`unsafe` stays unsafe**: calls to DLLs and to C can do anything.
- **The other DLLs that a program names** with `--dll` are looked for by Windows in its usual order, beside the program first. Don't run a program from a folder where others can write.
- **Windows' own rules for names still hold**: `FILE` and `file` are the same file, and dots and spaces at a name's end don't count. A program that compares names must know that.
- **A port that a program listens at** can on Windows also be taken by another program of the same user that asks for it.
- **A panic or an abort ends the program**, so a server that panics on a request is down until it is started again.
- There is no Control Flow Guard and no shadow stack in the `.exe`.
- **Android**: names are looked up at 1.1.1.1 and 8.8.8.8, and so Cloudflare or Google sees them. Any app on the phone can reach a port of 127.0.0.1, so keep the secret key in the address, as the examples do. The host app lets Android copy the app's folder to the user's own backup; set `android:allowBackup="false"` in its manifest if it holds secrets.
- **The kit's key for signing APKs is public**, for tests only.
