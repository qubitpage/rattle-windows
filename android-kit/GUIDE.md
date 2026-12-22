# Writing Android apps in Rattle

From a Rattle source file to an `.apk` that runs on a phone, or an `.aab` for Google Play. **This is a preview.** The script runs on x86-64 Linux or in WSL 2; phones only run what it makes.

- [How it works](#how-it-works)
- [What you need](#what-you-need)
- [The first app](#the-first-app)
- [An app with its own screens](#an-app-with-its-own-screens)
- [What std does on Android](#what-std-does-on-android)
- [Without an app: adb and Termux](#without-an-app-adb-and-termux)
- [Publishing](#publishing)
- [C code, and faster programs](#c-code-and-faster-programs)
- [What is missing](#what-is-missing)

## How it works

Your program becomes one ARM64 executable with everything in it. The APK carries it with a small host app in Java, which starts it and shows it in one of two ways:

| Your program | The host app shows |
|---|---|
| First prints `http://127.0.0.1:PORT/...` | The pages that your program serves, full screen. This is how to make a real app |
| Prints anything else | A console: what the program prints, and a line to type input |

You don't write any Java. The host app is one file, [`MainActivity.java`](host/src/com/qubitpage/rattlehost/MainActivity.java), if you want to change it.

## What you need

- [The kit](https://github.com/qubitpage/rattle-windows#start), on x86-64 Linux or in WSL 2, Java 17 or later, and `zip`.
- The Android SDK's build tools and a platform. With the [command-line tools](https://developer.android.com/studio#command-line-tools-only):

```sh
sdkmanager --sdk_root=$HOME/android "build-tools;36.0.0" "platforms;android-36" "platform-tools"
```

- A phone or tablet with **Android 10 or later and a 64-bit ARM processor**. A few cheap phones have a 64-bit processor with a 32-bit Android, such as some Galaxy A13; those refuse the app.

## The first app

```sh
cd android
./build-apk.sh examples/phone.rt com.example.phone "My first app"
adb install phone.apk
```

`phone.rt` is an ordinary console program. Its two first lines are the same as in any program:

```rust
#![dialect(Rust)]
#![targets("x86_64-linux")]
```

ARM64 takes crates for `x86_64-linux`: the system calls and the standard library are the same, and the compiler translates the code. `cfg(target_os = "linux")` is true on Android too.

`build-apk.sh` puts in two versions of the program: `arm64-v8a` for phones, and `x86_64` for emulators and Chromebooks. `ABIS=arm64-v8a` leaves the second one out.

## An app with its own screens

[`examples/tasks.rt`](examples/tasks.rt) is a complete app: a list of tasks that it keeps in a file, in light and dark. Its pattern:

```rust
fn main() -> io::Result<()> {
    let folder = PathBuf::from(env::var("HOME").unwrap());     // the app's private folder
    let key = random_key()?;                                   // from /dev/urandom
    let listener = TcpListener::bind(("127.0.0.1", 0))?;       // any free port
    println!("http://{}/{}/", listener.local_addr()?, key);    // the host app opens this
    for stream in listener.incoming() { /* answer it */ }
    Ok(())
}
```

- **Keep the key.** Other apps on the phone can reach the port too. A path that they can't guess, and a 404 for everything else, keeps them out.
- The pages are HTML, CSS and JavaScript, and everything behind them is yours in Rattle. Links to other sites open in the phone's browser.
- `println!` after the first line, and `eprintln!`, go to Android's log: `adb logcat -s Rattle`.
- The same source runs on Linux and Windows, where you can open the address in a browser. That is the quickest way to work on it.

## What std does on Android

| | |
|---|---|
| Files | In the app's own folder, `HOME`, where the program also starts. `TMPDIR` is its cache. Android gives an app no other folders |
| Network | TCP, UDP and names. Android doesn't tell a program which name servers the phone uses, so names are looked up at 1.1.1.1 and 8.8.8.8 |
| Threads, locks, channels, atomics, time | As on Linux |
| Arguments | None in an app |
| Starting other programs | Rattle's std has no `Command` yet, on any system |
| A panic | Prints its message and ends the program; the host app shows it |

Android may end the program while the app is in the background, so save when something changes and not at the end.

## Without an app: adb and Termux

```sh
TARGET=aarch64-linux ./build.sh examples/hello.rt      # in the kit's folder
adb push hello /data/local/tmp/ && adb shell /data/local/tmp/hello Ana
```

The same file runs on ARM64 Linux: Raspberry Pi OS (64-bit), AWS Graviton, or Termux on the phone.

## Publishing

`build-apk.sh` signs with a key for tests. For others, make your own key once and keep it safe, because updates need the same one:

```sh
keytool -genkeypair -keystore my.keystore -alias me -keyalg RSA -keysize 4096 -validity 10000
KEYSTORE=my.keystore KEY_ALIAS=me KEYSTORE_PASS='...' VERSION=1.0 CODE=1 ICON=icon.png ./build-apk.sh app.rt com.you.app "Your app"
```

### Google Play

Google Play takes new apps as an `.aab`. Download [`bundletool`](https://github.com/google/bundletool/releases) once, to `~/android/bundletool/bundletool.jar`, and add `AAB=1`:

```sh
AAB=1 KEYSTORE=my.keystore KEY_ALIAS=me KEYSTORE_PASS='...' VERSION=1.0 CODE=1 ICON=icon.png ./build-apk.sh app.rt com.you.app "Your app"
```

This makes `app.aab` beside `app.apk`. Upload the `.aab`; your key is then the *upload key*, and Google signs what phones get. Use a higher `CODE` for each update. To see what a phone would get, without Google Play:

```sh
java -jar bundletool.jar build-apks --bundle=app.aab --output=app.apks --connected-device --ks=my.keystore --ks-key-alias=me
java -jar bundletool.jar install-apks --apks=app.apks
```

The app is made for Android 16 (API 36) and runs from Android 10. We haven't put one through Google's own review.

## C code, and faster programs

```sh
LEVEL=-O3 ./build-apk.sh app.rt com.you.app "Your app"
```

`LEVEL=-O3` runs the whole optimizer, for phones too. C files work for ARM64 Linux, with `C="numbers.c" TARGET=aarch64-linux ./build.sh app.rt` and `aarch64-linux-gnu-gcc`. Those programs need that Linux's C library, so they don't run in an Android app: `build-apk.sh` takes none.

## What is missing

- C code in apps.
- Android's own functions, such as the camera, notifications and sensors, unless you add them to the Java host.
- 32-bit phones, and Android 9 or earlier.
- **Proofs of the last steps.** The translation to ARM64 is tested on real processors and [proved piece by piece with Z3](https://github.com/qubitpage/rattle-windows/blob/main/docs/proof/README.md), on assumptions that are written there; the system layer is tested only.
- **An audit by others.** See [our own security review](https://github.com/qubitpage/rattle-windows/blob/main/docs/security/REVIEW.md).
