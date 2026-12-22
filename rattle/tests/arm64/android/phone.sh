#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# phone.sh FOLDER OUT: tests a phone that adb is connected to. FOLDER has bin.tgz (the programs), arm and digest (the
# instructions), run-arm, run.sh, soak, bench, ordering, and tasks, phone, sandbox and soak.apk.
# APPS_ONLY=1 leaves out all but the apps.
F=$(cd "$1" && pwd); O=$2; mkdir -p "$O"; T=/data/local/tmp/rattle; R="$O/report.txt"
say() { echo "$@" | tee -a "$R"; }
prop() { adb shell getprop "$1" | tr -d '\r'; }
say "phone: $(prop ro.product.manufacturer) $(prop ro.product.model), Android $(prop ro.build.version.release), $(prop ro.product.cpu.abilist)"
say "kernel: $(adb shell uname -rm | tr -d '\r'), pages of $(adb shell getconf PAGE_SIZE | tr -d '\r') bytes, processor: $(prop ro.soc.manufacturer) $(prop ro.soc.model)"
if [ -z "$APPS_ONLY" ]; then
adb shell "rm -rf $T; mkdir -p $T/tmp"; for f in bin.tgz arm run-arm run.sh soak bench ordering; do adb push "$F/$f" $T/ > /dev/null; done
adb shell "cd $T && tar xzf bin.tgz && chmod 755 run-arm run.sh soak bench ordering"
adb shell "cd $T && ./run-arm arm out 60 digest 2>&1" | tr -d '\r' | tee -a "$R"; adb pull $T/out "$O/digest" > /dev/null
cmp "$O/digest" "$F/digest" && say "instructions: every result is the same as on x86-64" || say "instructions: DIFFERENT"
say "programs:"; adb shell "cd $T && TMPDIR=$T/tmp HOME=$T/tmp sh run.sh bin 4" | tr -d '\r' | tee -a "$R"
say "soak: $(adb shell "cd $T/tmp && ../soak 45" | tr -d '\r')"; say "races:"; adb shell "$T/ordering 8" | tr -d '\r' | tee -a "$R"; say "speed:"; adb shell "$T/bench" | tr -d '\r' | tee -a "$R"
fi
type_in() { # TEXT: into the first text field on the screen
  b=; for try in 1 2 3 4; do [ "$b" ] || { sleep 1; adb shell uiautomator dump /data/local/tmp/ui.xml > /dev/null 2>&1; b=$(adb shell cat /data/local/tmp/ui.xml | tr '>' '\n' | grep 'android.widget.EditText' | head -1 | sed -E 's/.*bounds="\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]".*/\1 \2 \3 \4/'); }; done
  set -- "$1" $b; [ "$5" ] || { say "no text field"; return; }
  adb shell input tap $((($2 + $4) / 2)) $((($3 + $5) / 2)); sleep 1; adb shell input text "$1"; sleep 1; adb shell input keyevent 66; sleep 2; }
adb shell input keyevent 224; adb shell wm dismiss-keyguard
for a in tasks phone sandbox soak; do
  p=com.qubitpage.rattle.$a; adb uninstall $p > /dev/null 2>&1; adb install -r "$F/$a.apk" > "$O/install-$a.txt" 2>&1; grep -q Success "$O/install-$a.txt" || say "NOT INSTALLED: $(cat "$O/install-$a.txt")"; adb logcat -c; adb shell am start -W -n $p/com.qubitpage.rattlehost.MainActivity > /dev/null; sleep 5
  case $a in
    sandbox) say "the phone's own network: $(adb shell ping -c 2 -W 3 1.1.1.1 | grep -o '[0-9]* received')" ;;
  esac
  case $a in
    tasks) type_in 'Buy%smilk'; type_in 'Call%sthe%smechanic'; adb shell am force-stop $p; adb shell am start -W -n $p/com.qubitpage.rattlehost.MainActivity > /dev/null; sleep 4; adb exec-out run-as $p true 2> /dev/null ;;
    phone) type_in 'one%stwo%sone' ;;
    sandbox) sleep 8 ;;
    soak) sleep 22 ;;
  esac
  adb exec-out screencap -p > "$O/$a.png"; adb logcat -d -s Rattle AndroidRuntime DEBUG libc | tr -d '\r' > "$O/log-$a.txt"
  say "app $a: crashes of the host: $(grep -c "Process: $p," "$O/log-$a.txt")"; grep ' Rattle ' "$O/log-$a.txt" | sed 's/.*Rattle *: //' | tail -30 | tee -a "$R"
done
adb shell "rm -rf $T"; say "done"
