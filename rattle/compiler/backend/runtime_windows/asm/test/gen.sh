#!/bin/bash
# Regenerates blobs.h and imports.h for the harness from ../dispatch.bin, ../prestart.bin, ../imports.py, then builds harness.exe.
set -e
cd "$(dirname "$0")"
python3 - <<'PY'
import re,runpy
b=lambda p: ",".join(str(x) for x in open(p,"rb").read())
d=open("../dispatch.bin","rb").read(); p=open("../prestart.bin","rb").read()
open("blobs.h","w").write(f"static const unsigned char DISPATCH[{len(d)}] = {{{b('../dispatch.bin')}}};\nstatic const unsigned char PRESTART[{len(p)}] = {{{b('../prestart.bin')}}};\n")
src=open("../imports.py").read()
dlls=re.search(r"DLLS\s*=\s*\[(.*?)\]",src,re.S).group(1)
imps=re.findall(r'\((\d),"(\w+)"\)',src)
dl=re.findall(r'"([^"]+)"',dlls)
open("imports.h","w").write("static const char *DLLS[] = {"+", ".join(f'"{x}"' for x in dl)+"};\nstatic const struct { int dll; const char *name; } IMPORTS[] = {"+", ".join(f'{{{a}, "{n}"}}' for a,n in imps)+f"}};\n#define IMPORT_COUNT {len(imps)}\n#define DLL_COUNT {len(dl)}\n")
print(len(imps),"imports",len(d),"dispatch bytes")
PY
x86_64-w64-mingw32-gcc -O1 -o harness.exe harness.c thunk.S -lshell32 -lsynchronization -luser32
