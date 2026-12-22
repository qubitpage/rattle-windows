# Builds a program from a Rattle source file, on Windows itself. build.cmd starts this.
#   build examples\hello.rt                 makes hello.exe
#   build examples\clicks.rt my-app         makes my-app.exe
#   build FILE -Level O3                    makes faster code, for a release
#   build FILE -Dll "some.dll,user32.dll:EnumWindows,IsWindowVisible"   lets it call DLLs: a file, a .def file, or a name with functions
#   build FILE -Target aarch64-linux        makes one for ARM64 Linux, and for Android's command line; also aarch64-macos, x86_64-linux
# A program of several files: give the file with `main`; the others are found through its `mod` lines.
param([string]$Source, [string]$Name = "", [string]$Level = "", [string[]]$Dll = @(), [string]$Target = "x86_64-windows")
$ErrorActionPreference = "Stop"
$kit = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Source -or -not (Test-Path -LiteralPath $Source -PathType Leaf)) { Get-Content $MyInvocation.MyCommand.Path | Select-Object -Skip 1 -First 6; exit 2 }
if (-not $Name) { $Name = [IO.Path]::GetFileNameWithoutExtension($Source) }
$crate = [regex]::Replace([IO.Path]::GetFileName($Name), "[^A-Za-z0-9_]", "_")
$crates = @("core", "os", "access", "global", "alloc", "heap", "std"); $uses = "core,std"; $libs = @(); $below = ""
foreach ($c in $crates) {
  # For ARM64 the library is compiled along, from its source.
  if ($Target -like "aarch64-*") { $libs += "$c=$kit/library/$c/src/lib.rt$below"; $below += ",$c" } else { $libs += "$c=$kit/lib/$c.rti" }
}
$files = @(Get-Item -LiteralPath $Source)
if (Select-String -LiteralPath $Source -Pattern '^ *(pub )?mod ' -Quiet) { $files = @(Get-ChildItem -LiteralPath (Split-Path -Parent (Resolve-Path -LiteralPath $Source)) -Recurse -Filter *.rt) }
if ($files | Select-String -Pattern '(^|[^A-Za-z0-9_.:])windows::' -Quiet) { $libs += "windows=$kit/windows/src/lib.rt,core,std"; $crates += "windows"; $uses += ",windows" }
$out = if ($Target -eq "x86_64-windows") { "$Name.exe" } else { $Name }
$options = @("build", "--unproved"); if ($Level) { $options += "-" + $Level.TrimStart("-") }
$options += "--target", $Target, "--crate-name", $crate, "--output", $out, "--library-crates", ($crates -join ",")
# A part that names no DLL is one more function of the DLL before it.
$dlls = @()
foreach ($d in ($Dll -join ",") -split ",") {
  if ($d -match '\.(dll|def)(:|$)') { $dlls += $d } elseif ($d -and $dlls) { $dlls[-1] += ",$d" } elseif ($d) { "-Dll: '$d' isn't a DLL"; exit 2 }
}
foreach ($d in $dlls) { $options += "--dll", $d }
& "$kit\rattle.exe" @options @libs "$crate=$Source,$uses"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$out
