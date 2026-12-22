#!/bin/bash
# Regenerates the import list, offsets, and runtime_windows/src/blobs.rt from the assembly and emu.c.
# Needs GNU binutils and mingw-w64 (x86_64-w64-mingw32-gcc, -as, -ld, -objdump).
set -e
cd "$(dirname "$0")"
R=${1:?path to the rattle folder of the repository}
M=x86_64-w64-mingw32
python3 imports.py "$R/compiler/backend/object/src/windows.rt"
# prestart: a plain blob
as --64 -o prestart.o prestart.S
objcopy -O binary -j .text prestart.o prestart.bin
[ -z "$(objdump -r prestart.o | grep R_X86)" ] || { echo "prestart has relocations"; exit 1; }
# dispatch + emu: linked into one block with no relocations
$M-as -o dispatch.o dispatch.S
$M-gcc -c -O2 -std=gnu11 -ffreestanding -fno-builtin -nostdlib -fno-stack-protector -mno-stack-arg-probe \
  -fno-asynchronous-unwind-tables -fno-unwind-tables -fno-jump-tables -mgeneral-regs-only -masm=intel -Wall -Werror \
  -o emu.o emu.c
bad=$($M-objdump -r emu.o dispatch.o | awk '/IMAGE_REL_AMD64/ && $2 !~ /REL32/' | head -5)
[ -z "$bad" ] || { echo "absolute relocations:"; echo "$bad"; exit 1; }
$M-ld -T link.ld --image-base 0 -e dispatch -o emu.exe dispatch.o emu.o
$M-objcopy -O binary -j .text emu.exe dispatch.bin
first=$($M-objdump -d emu.exe | awk '/<dispatch>:/{print $1; exit}')
[ "$first" = "0000000000001000" ] || { echo "dispatch is not first: $first"; exit 1; }
python3 blobs.py "$R/compiler/backend/runtime_windows/src/blobs.rt"
echo "prestart $(stat -c%s prestart.bin) bytes, system calls $(stat -c%s dispatch.bin) bytes"
