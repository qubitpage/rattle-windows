# What is proved

Anthropic's theorems say that the file that runs does what the program's verified form says, on x86-64 Linux. [Their threat model](../../rattle/docs/THREAT_MODEL.md) says what they rest on. This page says exactly how far that reaches on Windows, on ARM64 Linux and Android, and on macOS.

| | x86-64 Linux | Windows | ARM64 |
|---|---|---|---|
| The compiler's middle form (MIR) is what the source says | trusted, not proved | the same | the same |
| The program, as MIR, keeps its contracts (`requires`, `ensures`, `#[total]`) and is safe in memory | proved | proved, with the steps below | proved, with the steps below |
| Machine code does what the MIR says | proved, for programs without C | proved for the x86-64 code; and the code of each function in the `.exe` is checked to be that code | proved for the x86-64 code; and [the code in the linked file](#a-linked-arm64-program) is proved to do the same |
| Several threads | proved, on x86-64's memory | the same code, on the same processor | [proved](#threads-on-arm64) that ARM64 shows nothing that x86-64 would not |
| The system puts the file in memory as the linker meant it | a model of Linux | [checked for each file](#loading) by the format's rules, and compared with real processes | the same |
| The linker, which makes the file | proved | checked for each `.exe` | proved for each file |
| The runtime: start, threads, memory, waits | proved | tested | its translation is proved for each file; its x86-64 form is tested |
| Our routine for system calls | – | [every register is kept: proved](#the-system-layer); what each call does: tested | [registers, numbers, structures and memory: proved](#the-system-layer); what Linux then does is Linux's |

So **there is still no single theorem for a whole Windows or ARM64 program.** There is a chain of proofs and checks with different tools, on the assumptions below. For macOS, the column for ARM64 holds, but for two things: the loading is not checked against a model, only by running, and what our system layer does in each call is tested. What is only tested: what our system layers for Windows and macOS do in each call, the x86-64 form of the runtime that Windows and ARM64 share, and programs with C.

## A program whose machine code is proved

```sh
rattle verdict … --mir app.mir      # on x86-64 Linux: checks the whole proof, then writes the MIR that it is about
rattle compile --target x86_64-windows … app.mir
```

`verdict` is Anthropic's step, and `--mir` writes the verified form of the program "for another backend". `compile` is ours. It gives that file to the compiler's proved backend, whose theorem `Builds` says that its x86-64 code does what the MIR says. Then:

- **For x86-64 Linux** it writes what the proved linker made. For Rattle's `bank`, without optimization and with `-O3`, that was byte for byte the executable that `verdict` itself writes.
- **For Windows** the same functions get our system layer in place of Linux's, and our linker.
- **For ARM64** they are translated as well.

(In 0.3.0, `compile` used a backend that no theorem covers. The new one is in the sources, and in the kit from 0.4.0.)

### Is the code in the `.exe` the proved code?

Our linker and the theorem are apart, so we check the file itself. [`same_code.py`](../../rattle/tests/windows/proof/same_code.py) takes the Linux executable, which the theorem is about, and the `.exe`, and compares:

- each function's bytes, all but the distances to other things;
- where each distance leads: to the same function, the same constant or the same variable in both;
- what each variable holds at the start, and the addresses in it.

| | `bank` | `bank -O3` |
|---|---|---|
| Functions of the program and its libraries that are the same | 371 of 371 | 288 of 288 |
| The system layer, which is another | 310 | 10 |
| Variables, and addresses in them, that are the same | 32 and 56 | 31 and 35 |

We compared Rattle's 466 test programs in the same way, at both levels: **all 932 pairs are the same**. Their MIR came from Anthropic's `verified mir`, which writes the same file without a proof. So this says that our linker keeps the code as it is, and not that those programs are proved.

We also ran them. On x86-64 Linux all 932 gave what they should. For ARM64, in an emulator, all did once we had taught the translator one thing that this code showed: two ways to one instruction that set the flags differently. For Windows, under Wine, 925 of 932 did. The other seven are two network programs that fail under Wine with the released 0.3.0, too, and pass on Windows, and two that depend on where memory lies and on the clock. `bank` ran 20 times at each level on Windows Server 2025, always right. `verdict` proved `bank` with the whole proof.

**Does it see mistakes?** We changed one random bit in each of 527 copies of `bank`'s `.exe`, in its functions, constants and addresses. It found all 527.

It relies on the names that the Linux executable has for its functions, on Capstone to find the distances in the code, and on the file being [loaded as its headers say](#loading). The same bytes mean the same only if the system layer keeps its side of the bargain: the registers and the stack at the start, and what each call gives back. [What is proved of that](#the-system-layer) is the registers; the rest is tested.

## A linked ARM64 program

```sh
rattle compile --target aarch64-linux --x86-64-output app.x86 … app.mir
python3 rattle/tests/arm64/proof/linked.py app.x86 app PLACES
```

`--x86-64-output` writes the x86-64 Linux executable whose code was translated, which the theorem is about. It also writes `app.x86.whole`: the same program with ARM64's runtime, before its translation.

[`linked.py`](../../rattle/tests/arm64/proof/linked.py) reads both finished files. It cuts each function between its instructions, and from each cut it runs both processors with Z3 and Bitwuzla, from any registers and memory that are alike, up to the next cut. Both have to go to the same cut or the same item, alike again, over all branches, tables and loops. So it is a proof about the bytes that run, after the translator and the linker, and also about what lies between instructions. ARM64's code may read and write only where x86-64's does, and it may leave nothing in its stack pointer.

| Program | The program's functions | With the runtime |
|---|---|---|
| `bank` | 214 of 214 | 347 of 347 |
| `bank -O3` | 146 of 146 | 279 of 279 |
| All atomic operations, with threads | 815 of 815 | 948 of 948 |
| The same, `-O3` | 783 of 783 | 916 of 916 |
| Rattle's 466 test programs, at both levels: **not finished**, 1,173 pairs of files so far | 560 of 587 | 562 of 586 |

All constants and variables are the same as well, and the addresses in them lead to the same items.

Of the 466 programs, 51 pairs so far had one or a few pieces of code left open: long divisions, doubles saved whole (see below), jump tables of one kind, and a mistake in the checker itself. The checker now decides each kind that we have looked at, and it runs over those programs again. This page will have the final numbers. All of the programs whose run is done also printed what they do on x86-64 Linux.

**macOS.** `linked.py` reads its files too, as `linked.py app.x86 app-macos:app-linux PLACES`; the file for ARM64 Linux only gives the sizes of the functions, on which nothing rests.

So far one program, `language/futures/resumes`, was proved for macOS in this way, without optimization and with `-O3`: 39 of 39 and 11 of 11 functions. The other programs are next.

What it rests on, besides what [the translator's proof](#the-translator-from-x86-64-to-arm64) does:

- **Addresses are names.** An item's address stands for the same item in both files. So this holds for programs that don't count on the numbers of the addresses of code, constants and variables.
- **x86-64's code reads only within its jump tables**, and the theorem about it says so.
- **Saved halves.** The optimizing generator sometimes saves a vector of 16 bytes with an instruction for 32, and ARM64's code saves the 16. And a register that holds one double may be saved whole, though what is above the double is not the same on both. The proof takes it that no other instruction reads the rest from the frame; for the doubles it checks that none names it.
- **Divisions of whole numbers.** Where numbers of 64 bits fit in 32, the proof uses the fact that their quotient does too. `control.py` checks that fact for up to 20 bits.
- **The hint** of where to cut comes from the translator. If it were wrong, the proof would fail; nothing rests on it.

**Does it see mistakes?** We turned one random bit at a time in the ARM64 code of `bank`, 800 times in all. For 757 the proof no longer held. We read the other 43: each made no difference, as in code that never runs, or in flags that nothing reads.

## Threads on ARM64

ARM64 shows other threads a thread's loads and stores in orders that x86-64 doesn't. The translator puts in barriers for that. Three things together say that they are enough:

1. [`threads.py`](../../rattle/tests/arm64/proof/threads.py) proves with Z3 that with these barriers, each run that ARM64's rules allow is one that x86-TSO allows, with the same reads and writes. That is the memory of x86-64 on which Rattle's theorem stands. There is no bound: it holds for any number of threads, accesses and places. If one rule or barrier is left out, a proof fails, for each of the 13.
2. `linked.py` checks in the finished file that each access that may race has its barriers, and that an exclusive store that failed is tried again from its load.
3. [`generate.py`](../../rattle/tests/arm64/threads/generate.py) makes a program with all atomic operations, on each type, through pointers, statics, slices and locals: 592 functions at each level, and all have their barriers.

It rests on the description of ARM64's and x86-64's memory by Alglave, Deacon and others, which the makers of the processors use too, on atomics that are aligned and not read in parts, on system calls that order memory, as Linux's do when they start, wake or end a thread, and on the program not racing outside atomics. Safe Rattle can't, and a verdict covers the rest. The step from a run without races to all runs is an argument on paper, in the file.

**This found a mistake in 0.3.0 and before.** If a function kept an atomic in its own frame and lent it to another thread, code without `-O3` reached it without barriers: 99 of the 592 test functions. No test had failed for it. It is fixed in the sources, and will be in 0.4.0. Until then, in programs for ARM64 and Android, put an atomic that threads share in an `Arc` or a `static`, and not in a local variable.

## Loading

[`loaded.py`](../../rattle/tests/loading/loaded.py) checks a file against each rule that Microsoft's "PE Format", or ELF and Linux, have for what a linker writes, and makes the memory that the system has to make from it. It proves the program's own first step: the loop that adds the program's address to its pointers. Then it compares that with real processes, which `memory.ps1` and `memory.py` stop before their first instruction, and again after the loop.

| | Rules broken | Memory of the real process |
|---|---|---|
| Four programs for Windows, on Windows Server 2025 | 0 of 402 to 621 | every byte the same, and the rights of each page |
| Four for ARM64, on Linux 6.18 on a Graviton processor | 0 of 133 to 352 | the same |
| Three for x86-64 Linux 6.18 | 0 of 133 to 352 | the same |

After the loop, 14 to 16 words differ, which the start of the program has set by then.

## The system layer

- **ARM64**, [`system/run.sh`](../../rattle/tests/arm64/system/run.sh): the 127 pairs of call numbers are the same calls in Linux's own headers; CBMC proves of the C code, for each number from 0 to 480 and all arguments, that it stays within its memory, and that the structures and flags that differ between the processors are carried over field by field and bit by bit; and Z3 proves of the assembly that the arguments get to the right places and that every register comes back. This found that a count for `epoll_wait` with bits above its lower half could have let Linux write past a buffer. Rattle's own library never passes one. It is fixed.
- **Windows**, [`registers.py`](../../rattle/tests/windows/proof/registers.py): on every way through the assembly, all registers but the answer's and the two that a call may change come back as they were. What the 1,556 lines of C do, which make Linux's calls out of Windows' functions, is [tested](../windows/TESTS.md) and not proved.
- **macOS**, [`registers.py`](../../rattle/tests/macos/registers.py): the arguments and the table of the system's functions get to the C code, and all registers with a value, the 128 bits of each vector register among them, come back, after a call and after starting a thread. That a new thread finds its first values is not proved yet, and is tested. What the 1,572 lines of C do is [tested](../apple/TESTS.md) and not proved.

## The compiler itself

Anthropic proves large parts of the compiler too. We changed some of those parts, so we checked their proofs again, with `bazel test //compiler:proved` and the verdicts: **306 of 306 pass** with the targets for Windows and ARM64 Linux, among them the linker, the code generators, the adapters for C, and `verified`, the small compiler whose whole program has a theorem.

What the ports add is in crates of its own, for which there is no theorem, and nothing that is proved depends on them: `backend/arm64`, `backend/runtime_windows`, `backend/runtime_macos`, `backend/codegen/targets`, `backend/abi/ffi/targets`, `cli/targets` and `cli/windows`. The command `rattle` contains them, so in this fork **`rattle` itself has no verdict**, while in Anthropic's Rattle it has one. If you need a compiler that is proved from end to end, for programs for x86-64 Linux, use [Anthropic's](https://github.com/anthropics/rattle).

## The translator from x86-64 to ARM64

[`prove.py`](../../rattle/tests/arm64/proof/prove.py) takes each piece of code that the translator is given in the tests and what it made of it. It gives both to Z3, and what Z3 can't decide to Bitwuzla. They look for registers and memory for which the two differ. PROVED means that there are none, not that none was found in some tries.

| | |
|---|---|
| Pieces of code, with other registers and sizes for each kind | 21,980 |
| **PROVED: the same for all registers and memory** | **21,980** |
| UNKNOWN: both solvers ran out of time | 0 |
| WRONG | **0** |
| Kinds of which every piece is proved | 1,161 of 1,161 |

What the code finds in the flags and in every register that the translator may use is unknown to the prover, too, so nothing can rest on it.

Three translations have loops, which are too long for that. [`loops.py`](../../rattle/tests/arm64/proof/loops.py) proves them by induction, on the bytes that the translator writes: the division of 128 bits by 64, for each register that can hold the divisor, and `pdep` and `pext`. `prove.py` then takes the loop's result as given.

What this rests on:

- **Z3 and Bitwuzla.** Neither writes a proof here that something smaller checks.
- **Valgrind's models of both processors** (pyvex), which say what each instruction means. In two places they round twice where the processors round once (`fmla` on vectors, and 64-bit integers to singles); the prover puts that right.
- **Arithmetic on floats** is a function that the solvers know only by name: the proof is that both sides give the same numbers to the same IEEE operation, up to which NaN comes out.
- **One thread.** [Another proof](#threads-on-arm64) is about several.
- **Atomics are aligned**, as Rust's rules say. **Where x86-64 stops the program**, as in a division whose result is too large, nothing is said.
- **The flags at the end of a piece** aren't compared, as compiled code doesn't leave them for its caller. The pieces that test flags read them.
- **The pieces in the tests.** The translator refuses to translate what it doesn't know, but the proof is of the pieces tried, not of the translator's own source. For a program, use [`linked.py`](#a-linked-arm64-program), which proves what it became.

**Does the prover see mistakes?** `control.py` turns one bit in the translated code. Of 500 changed pieces it found a difference in 360 and ran out of time for 105. The other 35 it proved, and we read them: the turned bit made no difference to the result, as in a barrier, which means nothing to one thread, or in a register that is written again before it is read.

## Repeat it

```sh
pip install z3-solver bitwuzla pyvex archinfo capstone pefile pyelftools
cd rattle/tests/arm64/proof
python3 ../instructions/cases.py X86 1 20 # the pieces; TRANSLATE is ../instructions/translate.rt, built
TRANSLATE X86 ARM64
python3 prove.py X86 ARM64 0/4 300        # one of four parts, with 300 seconds for each question
python3 loops.py X86 ARM64
python3 control.py X86 ARM64 400 20
python3 ../../windows/proof/same_code.py app-linux app.exe
python3 linked.py app.x86 app PLACES 4 CACHE          # a linked program; PLACES is places.rt, built like TRANSLATE
CUTS=cuts python3 linked.py app.x86 app PLACES 4 CACHE; python3 linked_control.py app.x86 app PLACES CACHE cuts 400
python3 threads.py; python3 threads.py --control      # threads
python3 ../../loading/loaded.py app.exe               # loading; then memory.ps1 or memory.py, and loaded.py with what they wrote
../system/run.sh; python3 ../../windows/proof/registers.py   # the system layers; the first needs CBMC
```
