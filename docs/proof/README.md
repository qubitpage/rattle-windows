# What is proved

Anthropic's theorems say that the file that runs does what the program's verified form says, on x86-64 Linux. [Their threat model](../../rattle/docs/THREAT_MODEL.md) says what they rest on. This page says exactly how far that reaches on Windows and ARM64.

| | x86-64 Linux | Windows | ARM64 |
|---|---|---|---|
| The compiler's middle form (MIR) is what the source says | trusted, not proved | the same | the same |
| The program, as MIR, keeps its contracts (`requires`, `ensures`, `#[total]`) and is safe in memory | proved | proved, with the steps below | proved, with the steps below |
| Machine code does what the MIR says | proved, for programs without C | proved for the x86-64 code; and the code of each function in the `.exe` is checked to be that code | proved for the x86-64 code that it is translated from |
| Each translated instruction does what the x86-64 one does | – | – | proved with Z3 and Bitwuzla for all 1,161 kinds of code in the tests, on the assumptions below |
| System calls, threads, start and exit | a model of Linux, proved against | tested | tested |
| The linker, which makes the file | proved | checked for each `.exe`, but for the system layer | tested |

So **no theorem covers a whole Windows or ARM64 program.** What is left is the system layer, the way that Windows loads the file, and on ARM64 the linker and what lies between instructions.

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

It relies on the names that the Linux executable has for its functions, on Capstone to find the distances in the code, and on the file being loaded as its headers say. The same bytes mean the same only if the system layer keeps its side of the bargain: the registers and the stack at the start, and what each call gives back. That is tested, not proved.

## The compiler itself

Anthropic proves large parts of the compiler too. We changed some of those parts, so we checked their proofs again, with `bazel test //compiler:proved` and the verdicts: **306 of 306 pass**, among them the linker, the code generators, the adapters for C, and `verified`, the small compiler whose whole program has a theorem.

What the ports add is in crates of its own, for which there is no theorem, and nothing that is proved depends on them: `backend/arm64`, `backend/runtime_windows`, `backend/codegen/targets`, `backend/abi/ffi/targets`, `cli/targets` and `cli/windows`. The command `rattle` contains them, so in this fork **`rattle` itself has no verdict**, while in Anthropic's Rattle it has one. If you need a compiler that is proved from end to end, for programs for x86-64 Linux, use [Anthropic's](https://github.com/anthropics/rattle).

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
- **One thread.** Nothing is said of the order in which other threads see memory. That is tested with races on real processors.
- **Atomics are aligned**, as Rust's rules say. **Where x86-64 stops the program**, as in a division whose result is too large, nothing is said.
- **The flags at the end of a piece** aren't compared, as compiled code doesn't leave them for its caller. The pieces that test flags read them.
- **The pieces in the tests.** The translator refuses to translate what it doesn't know, but the proof is of the pieces tried, not of the translator's own source, nor of each program that it translates.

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
```
