# What is proved

Anthropic's theorems say that the file that runs does what the program's verified form says, on x86-64 Linux. [Their threat model](../../rattle/docs/THREAT_MODEL.md) says what they rest on. This page says exactly how far that reaches on Windows and ARM64.

| | x86-64 Linux | Windows | ARM64 |
|---|---|---|---|
| The compiler's middle form (MIR) is what the source says | trusted, not proved | the same | the same |
| The program, as MIR, keeps its contracts (`requires`, `ensures`, `#[total]`) and is safe in memory | proved | proved, with the steps below | proved, with the steps below |
| Machine code does what the MIR says | proved, for programs without C | tested | tested |
| Each translated instruction does what the x86-64 one does | – | – | proved with Z3 for 1,088 of 1,106 kinds, on the assumptions below |
| System calls, threads, start and exit | a model of Linux, proved against | tested | tested |

## A program whose source and MIR are proved

```sh
rattle verdict … --mir app.mir      # on x86-64 Linux: checks the whole proof, then writes the MIR that it is about
rattle compile --target x86_64-windows … app.mir
```

`verdict` is Anthropic's step, and `--mir` writes the verified form of the program "for another backend". `compile` is ours: it takes that file, and nothing else, to machine code for Windows, ARM64 or Linux. So the proof covers everything down to the MIR, and **not** the code generator for that target, the linker, the system layer or the translator.

We tried `compile` with 58 of Rattle's test programs, for x86-64 Linux, ARM64 and Windows, without optimization and with `-O3`: 348 executables that all printed what they should. The MIR for that came from Anthropic's `verified mir`, which writes the same file without a proof. With the whole proof we did it for two: Rattle's `bank`, one of the first programs, and `cat`, whose theorem is about its input and output. `verdict` proved both, which took under 6 minutes on 8 processors. The MIR that it wrote for `bank`, compiled for the three targets at both levels, printed on Linux, on a Graviton3 and on Windows Server 2022 and 2025 what `bank` prints.

## The compiler itself

Anthropic proves large parts of the compiler too. We changed some of those parts, so we checked their proofs again, with `bazel test //compiler:proved` and the verdicts: **306 of 306 pass**, among them the linker, the code generators, the adapters for C, and `verified`, the small compiler whose whole program has a theorem.

What the ports add is in crates of its own, for which there is no theorem, and nothing that is proved depends on them: `backend/arm64`, `backend/runtime_windows`, `backend/codegen/targets`, `backend/abi/ffi/targets`, `cli/targets` and `cli/windows`. The command `rattle` contains them, so in this fork **`rattle` itself has no verdict**, while in Anthropic's Rattle it has one. If you need a compiler that is proved from end to end, for programs for x86-64 Linux, use [Anthropic's](https://github.com/anthropics/rattle).

## The translator from x86-64 to ARM64, with Z3

`rattle/tests/arm64/proof/prove.py` takes each piece of code that the translator is given in the tests and what it made of it. It gives both to Z3, which looks for registers and memory for which they differ. PROVED means that there are none, not that none was found in some tries.

| | |
|---|---|
| Pieces of code, three sets with other registers and sizes each | 9,621 |
| **PROVED: the same for all registers and memory** | **9,487** (98.6 %) |
| UNKNOWN: Z3 ran out of time, or the model lacks the instruction | 134 |
| WRONG | **0** |
| Kinds of which every piece is proved | 1,088 of 1,106 |

The 18 kinds with something unknown: division (5), `pdep` and `pext` (8), `pmaddubsw` (2), `psadbw` (1) and `popcnt` (2). They are tested against a real processor like all others, and not proved.

What this rests on:

- **Valgrind's models of both processors** (pyvex), which say what each instruction means. In two places they round twice where the processors round once (`fmla` on vectors, and 64-bit integers to singles); the prover puts that right.
- **Arithmetic on floats** is a function that Z3 knows only by name: the proof is that both sides give the same numbers to the same IEEE operation, up to which NaN comes out.
- **One thread.** Nothing is said of the order in which other threads see memory. That is tested with races on real processors.
- **Atomics are aligned**, as Rust's rules say.
- **The kinds of instructions in the tests**, about 1,130, each with several choices of registers and sizes. The translator refuses to translate what it doesn't know, but the proof is of the pieces tried and not of the translator's own source.

**Does the prover see mistakes?** `control.py` turns one bit in the translated code. Of 118 pieces that it could decide, it caught 110. We read the other 8: the turned bits made no difference to the result.
