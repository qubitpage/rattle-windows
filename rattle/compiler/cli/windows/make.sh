#!/bin/bash
# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# make.sh RATTLE OUT [LEVEL]: builds rattle.exe with the compiler RATTLE for Linux, from the sources in this repository. Run it in the
# folder that has `bootstrap/` and `compiler/`, after ./bootstrap.sh, which writes three of the crates.
set -e; here=$(cd "$(dirname "$0")" && pwd); rattle=$1; out=$2; level=${3--O3}
cd "$here/../../.."; source bootstrap/steps.sh; W=$(mktemp -d); mkdir -p $W/src/build
cp $here/src/*.rt $W/src/; from=compiler/cli/rattle/src
for m in bodies build config expand foreign interpret notes testing verified; do cp $from/$m.rt $W/src/; done
for m in crates executable fresh incremental jobs kept round schedule sources specialized stamp; do cp $from/build/$m.rt $W/src/build/; done
# The program that a theorem covers isn't made here, so every -O3 build goes the way of those for Windows.
python3 - $W/src/build.rt <<'P'
import re, sys
p = sys.argv[1]; s = open(p).read()
s = s.replace("mod whole;\n", "")
i = s.index("        Generator::Optimizing => {\n"); j = s.index("\n        }\n", i) + 11; s = s[:i] + s[j:]
s = s.replace("Generator::Optimizing if is_unproved_only(arguments) =>", "Generator::Optimizing =>")
open(p, "w").write(s)
P
args=()
needs() { case $1 in compiler/antt*|compiler/proving/*|compiler/cli/rattle) return 1;; esac; }
for c in $(crates compiler/cli/rattle); do needs $c || continue
  below=; for d in $(dependencies $c); do needs $d && below="$below,$(name $d)"; done; args+=("$(name $c)=$(root $c)$below"); done
: "${ARGS_FILE:=$W/arguments}"
main=; for d in $(dependencies compiler/cli/rattle); do needs $d && main="$main,$(name $d)"; done
printf "%s\n" build --unproved ${level:+$level} --unchecked-targets --target ${TARGET:-x86_64-windows} --crate-name rattle --output "$out" \
  --library-crates core,os,access,global,alloc,heap,std "${args[@]}" "rattle=$W/src/main.rt$main" > "$ARGS_FILE"
[ -z "$rattle" ] || "$rattle" "@$ARGS_FILE"
