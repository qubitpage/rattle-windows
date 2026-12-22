# What we tested on Android and ARM64

Results of version 0.2.0, 22 December 2026. They are tests, not proofs. The compiler makes x86-64 code, and a [translator](../../rattle/compiler/backend/arm64) turns it into ARM64 code while linking, so we compare everything with what x86-64 does.

## Where

| | System | Processor | Memory pages |
|---|---|---|---|
| AWS c7g.xlarge | Ubuntu, Linux 7.0 | Graviton3 | 4 KiB |
| A virtual machine (QEMU) | Linux 6.12.60 | QEMU's `max` | **16 KiB** |
| Google Pixel 11 Pro | Android 17 | Tensor G6 | 4 KiB |
| Samsung Galaxy S26 | Android 16 | Snapdragon SM8850 | 4 KiB |
| Xiaomi Redmi Note 13+ | Android 15 | MediaTek MT6886 | 4 KiB |
| Samsung Galaxy A25 | Android 14 | Exynos s5e8825 | 4 KiB |
| Xiaomi 13 | Android 13 | Snapdragon SM8550 | 4 KiB |
| Google Pixel 6 | Android 12 | Tensor | 4 KiB |
| Google Pixel 5 | Android 11 | Snapdragon 765G | 4 KiB |
| Google Pixel 3 | Android 10 | Snapdragon 845 | 4 KiB |

The phones are real ones, in AWS Device Farm in Oregon. [`phone.sh`](../../rattle/tests/arm64/android/phone.sh) runs everything below on a phone that `adb` is connected to.

## Anthropic's test programs

The same 466 programs as [for Windows](../windows/TESTS.md#anthropics-test-programs-on-both-systems), built from the same sources. [`run.sh`](../../rattle/tests/arm64/run.sh) compares every byte of standard output and standard error, and the exit status or the signal, with what x86-64 Linux gave.

| | The same | Different |
|---|---|---|
| Graviton3 | **466** | 0 |
| Linux with 16 KiB pages | **466** | 0 |
| Google Pixel 11 Pro, Android 17 | **466** | 0 |
| Samsung Galaxy S26, Android 16 | **466** | 0 |
| Xiaomi Redmi Note 13+, Android 15 | **466** | 0 |
| Samsung Galaxy A25, Android 14 | **466** | 0 |
| Xiaomi 13, Android 13 | **466** | 0 |
| Google Pixel 6, Android 12 | **466** | 0 |
| Google Pixel 5, Android 11 | **466** | 0 |
| Google Pixel 3, Android 10 | **466** | 0 |

## Every instruction

[`cases.py`](../../rattle/tests/arm64/instructions/cases.py) writes 12,750 pieces of code from about 550 forms of instruction, with registers, sizes and addresses at random: everything that the translator knows. Each runs from 60 random states on a real x86-64 processor and, translated, on ARM64. Then all registers, the flags that matter and the memory must be equal.

- 765,000 comparisons on Graviton3, on 16 KiB pages and on each phone: **all equal**.
- 1.7 million more with other random numbers, in an emulator: all equal.
- To check the check, we planted wrong instructions in the translator. It found them.

An instruction that the translator doesn't know is an error when you build, never a guess. None of the 466 programs has one.

## Memory order

x86-64 shows other threads the stores of a thread in order. ARM64 doesn't, and code that relies on it breaks rarely and at random. [`ordering`](../../rattle/tests/arm64/ordering/main.rt) makes threads race with atomics and counts the results that Rattle's rules forbid.

| | Races | Forbidden results |
|---|---|---|
| Graviton3, the translator's barriers taken out | 19 million | **941** |
| Graviton3 | 357 million | **0** |
| The 8 phones together | 1080 million | **0** |

## Heavy use

[`soak`](../../rattle/tests/windows/soak/src/main.rt) runs six threads that allocate, fill maps, write and read files, echo data over TCP and start threads, and checks every result.

| | Time | Rounds | Failures |
|---|---|---|---|
| Graviton3 | 1 hour | 2,195,552 | 0 |
| Linux with 16 KiB pages | 1 minute | 2,805 | 0 |
| Google Pixel 11 Pro | 45 seconds | 12,446 | 0 |
| Samsung Galaxy S26 | 45 seconds | 22,195 | 0 |
| Xiaomi Redmi Note 13+ | 45 seconds | 9,179 | 0 |
| Samsung Galaxy A25 | 45 seconds | 5,525 | 0 |
| Xiaomi 13 | 45 seconds | 16,770 | 0 |
| Google Pixel 6 | 45 seconds | 10,595 | 0 |
| Google Pixel 5 | 45 seconds | 5,119 | 0 |
| Google Pixel 3 | 45 seconds | 9,660 | 0 |

In that hour the memory in use stayed between 144 and 191 MB.

## Apps

On each phone we installed four apps made with [`build-apk.sh`](../../android-kit/build-apk.sh), as a user would:

| App | What it checks | Result |
|---|---|---|
| `tasks` | Its pages open, two tasks typed on the phone's keyboard, the app stopped and opened again | right on all 8 |
| `phone` | A console app that reads what is typed | right on all 8 |
| [`sandbox`](../../rattle/tests/arm64/android/sandbox.rt) | Inside Android's sandbox and its filter of system calls: files, folders, threads, time, memory, UDP, names, a web page, a panic | all pass on all 8 |
| `soak` | 20 seconds of the above inside an app | no failure on all 8 |

![The task list on the eight phones, from Android 10 to 17](phones.png)

[`reports/`](reports) has what each phone printed.

## Speed

Small programs, in milliseconds. They show only that the code is translated to something fast, not how it compares with other languages.

| | Fibonacci (35) | A map of 100,003 | Sort | Sum of floats |
|---|---|---|---|---|
| Graviton3 | 59 | 28 | 54 | 18 |
| Google Pixel 11 Pro | 144 | 30 | 41 | 13 |
| Samsung Galaxy S26 | 88 | 13 | 22 | 13 |
| Xiaomi Redmi Note 13+ | 92 | 38 | 56 | 16 |
| Samsung Galaxy A25 | 110 | 68 | 63 | 18 |
| Xiaomi 13 | 51 | 19 | 43 | 14 |
| Google Pixel 6 | 122 | 26 | 50 | 18 |
| Google Pixel 5 | 93 | 75 | 82 | 20 |
| Google Pixel 3 | 131 | 86 | 111 | 26 |

The typed task "Buy milk" became "But milk" on the Pixel 3: its keyboard corrects words. In the first round, the Pixel 11 Pro had no Wi-Fi when the sandbox test asked for a name, and the app said that no name server answered; with Wi-Fi back it passed.

## What we didn't test

- Phones with processors other than those above, tablets, Chromebooks and TVs.
- Days of continuous use: an hour is the longest.
- Rattle's tests that need Linux on x86-64 (`tests/programs/linux`), and those with proofs: no proof covers ARM64.

## What we found and fixed

- A thread that ended used its stack once more after giving it back. It crashed on ARM64 now and then.
- Android 10 ends an app that uses the system call `statx`, which later versions allow. The app now uses an older call there.

## Repeat it

```sh
bash rattle/tests/windows/conformance.sh KIT A          # the programs, and what x86-64 Linux prints
bash rattle/tests/arm64/conformance.sh KIT A B          # the same for ARM64
sh rattle/tests/arm64/run.sh B/bin 4                    # on an ARM64 computer; or add qemu-aarch64 as a third argument
bash rattle/tests/arm64/instructions/test.sh TRANSLATE  # TRANSLATE: tests/arm64/instructions/translate.rt, built with the compiler's crates
```
