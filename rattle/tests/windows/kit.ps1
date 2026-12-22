# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Tries the kit for Windows on Windows: its examples, its options, and whether its compiler writes the same bytes as the one for
# Linux.    kit.ps1 -Kit DIR [-Sources DIR -Built DIR]
# SOURCES has a folder for each of the programs of conformance.sh, with the name of its file with `main` in main-file.txt. BUILT has what the
# kit for Linux made of them, with the options below, from SOURCES as the current folder: a program has the paths of its files in it.
param([string]$Kit, [string]$Sources, [string]$Built)
$ErrorActionPreference = 'Continue'; [Console]::OutputEncoding = [Text.Encoding]::UTF8
function Say($n, $good, $more) { "$(if ($good) { 'ok  ' } else { 'FAIL' }) $n $more" }
$w = Join-Path $env:TEMP "rattle kit $([guid]::NewGuid().ToString("N").Substring(0, 8))"; New-Item $w -ItemType Directory | Out-Null; Copy-Item $Kit "$w\the kit" -Recurse; Set-Location $w
$b = "$w\the kit\build.cmd"; $e = "$w\the kit\examples"
$o = & $b "$e\hello.rt"; Say 'build hello.rt, in a folder with spaces' ($LASTEXITCODE -eq 0 -and "$(& .\hello.exe Ana)" -match 'argument 1: Ana') "$o"
$o = & $b "$e\hello.rt" fast -Level O3; Say '-Level O3 and a name' ($LASTEXITCODE -eq 0 -and "$(& .\fast.exe Ana)" -match 'argument 1: Ana')
foreach ($n in 'notes', 'clicks', 'web_server', 'https_get', 'run_program', 'message_box') { $o = & $b "$e\$n.rt"; Say "build $n.rt" ($LASTEXITCODE -eq 0 -and (Test-Path "$n.exe")) }
$p = Start-Process .\clicks.exe --auto -PassThru -Wait; Say 'clicks, built here' ($p.ExitCode -eq 3)
$o = & $b "$e\enum_windows.rt" -Dll "user32.dll:EnumWindows,GetWindowTextW,IsWindowVisible"; Say '-Dll with functions' ($LASTEXITCODE -eq 0) "$o"
$o = @(& .\enum_windows.exe); Say 'enum_windows, built here' ($LASTEXITCODE -eq 0 -and "$o" -match '^\d+ windows') "$($o[0])"
$o = & $b "$w\the kit\examples\hello.rt" phone -Target aarch64-linux; Say '-Target aarch64-linux' ($LASTEXITCODE -eq 0 -and [IO.File]::ReadAllBytes("$w\phone")[18] -eq 183)
New-Item two\src -ItemType Directory | Out-Null
"#![dialect(Rust)]`n#![targets(`"x86_64-windows`")]`nmod parts;`nfn main() { println!(`"{}`", parts::sum(20, 22)); }" | Set-Content two\src\main.rt -Encoding ascii
"pub fn sum(a: i32, b: i32) -> i32 { a + b }" | Set-Content two\src\parts.rt -Encoding ascii
$o = & $b two\src\main.rt two-files; Say 'a program of two files' ("$(& .\two-files.exe)" -eq '42') "$o"
'fn main() { let x: i32 = "a"; }' | Set-Content wrong.rt; $o = cmd /c "`"$b`" wrong.rt 2>&1"; Say 'an error in the source is told' ($LASTEXITCODE -ne 0 -and "$o" -match 'error') "$($o | Select-Object -First 1)"
if ($Sources) {
  $l = "$w\the kit\lib"; $same = 0; $bad = @(); $c = "$w\c.exe"; Set-Location $Sources
  foreach ($x in Get-ChildItem $Built -Filter *.exe) {
    $n = $x.BaseName; $f = Get-Content "$Sources\$n\main-file.txt"
    $a = 'build', '--unproved', '--target', 'x86_64-windows', '--crate-name', $n, '--output', $c, '--library-crates', 'core,os,access,global,alloc,heap,std'
    foreach ($k in 'core', 'os', 'access', 'global', 'alloc', 'heap', 'std') { $a += "$k=$l\$k.rti" }
    $null = & "$w\the kit\rattle.exe" @a "$n=$n/$f,core,std" 2>&1
    if ((Test-Path $c) -and (Get-FileHash $c).Hash -eq (Get-FileHash $x.FullName).Hash) { $same++ } else { $bad += $n }
    Remove-Item $c -EA 0
  }
  Say 'the same bytes as the compiler for Linux' ($bad.Count -eq 0) "$same programs $bad"
}
