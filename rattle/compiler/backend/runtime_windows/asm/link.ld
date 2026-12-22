/* One flat block: dispatch.S first, then emu.c's code and constants. Nothing writable. */
SECTIONS
{
  .text 0x1000 : {
    *dispatch.o(.text)
    *(.text) *(.text.*) *(.text$*)
    *(.rdata) *(.rdata.*) *(.rdata$*)
    *(.data) *(.data.*) *(.bss) *(.bss.*)
  }
  /DISCARD/ : { *(.pdata*) *(.xdata*) *(.reloc) *(.edata) *(.idata*) *(.debug*) *(.comment) *(.drectve) *(.CRT*) *(.tls*) }
}
