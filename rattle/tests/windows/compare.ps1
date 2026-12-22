# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Runs every program that conformance.sh packed and compares its output and exit status with what the same source
# gave on Linux.    compare.ps1 -Folder C:\conformance\win
param([string]$Folder)
$same = 0; $bad = @()
$work = Join-Path $env:TEMP 'rattle-conformance'
foreach ($exe in Get-ChildItem $Folder -Filter *.exe | Sort-Object Name) {
  $n = $exe.BaseName; Remove-Item $work -Recurse -Force -EA 0; New-Item $work -ItemType Directory | Out-Null
  $null = New-Item "$work-in" -ItemType File -Force
  $p = Start-Process $exe.FullName -WorkingDirectory $work -PassThru -NoNewWindow -RedirectStandardInput "$work-in" -RedirectStandardOutput "$work-out" -RedirectStandardError "$work-err"
  $null = $p.Handle
  if (-not $p.WaitForExit(120000)) { $p.Kill(); $bad += "$n TIMEOUT"; continue }
  $code = $p.ExitCode; $want = [int](Get-Content "$Folder\$n.code")
  $a = [IO.File]::ReadAllBytes("$work-out"); $b = [IO.File]::ReadAllBytes("$Folder\$n.want")
  $equal = [Convert]::ToBase64String($a) -eq [Convert]::ToBase64String($b)
  # A panic ends a Linux process by a signal (132 to its shell), and a Windows one with 101, as in Rust.
  if ($want -eq 132) { $want = 101 }
  # An abort is a breakpoint on both.
  if ($want -eq 133) { $want = -2147483645 }
  if ($equal -and $code -eq $want) { $same++ } else {
    $x = [Text.Encoding]::UTF8.GetString($a) -split "`n"; $y = [Text.Encoding]::UTF8.GetString($b) -split "`n"; $k = 0
    while ($k -lt $x.Count -and $k -lt $y.Count -and $x[$k] -ceq $y[$k]) { $k++ }
    $bad += "$n exit $code (Linux $want) line $($k+1): '$($x[$k])' Linux: '$($y[$k])' " + ((Get-Content "$work-err" -EA 0 | Select-Object -First 1))
  }
}
"same as Linux: $same"; "different: $($bad.Count)"; $bad
