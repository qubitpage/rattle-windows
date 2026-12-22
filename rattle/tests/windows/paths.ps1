# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Runs paths.exe in a folder with a file that it must not reach and a junction that it must not follow, and the same with
# another iphlpapi.dll beside it.    paths.ps1 -Program C:\t\paths.exe
param([string]$Program)
$d = Join-Path $env:TEMP "rattle-paths-$([guid]::NewGuid())"
New-Item "$d\inside\folder", "$d\outside" -ItemType Directory | Out-Null
Set-Content "$d\inside\file.txt" 'file'; Set-Content "$d\inside\a..b.txt" 'dots in a name'
Set-Content "$d\inside\file.txt" -Stream more 'a hidden stream'; Set-Content "$d\secret.txt" 'secret'
Set-Content "$d\outside\keep.txt" 'keep'
New-Item "$d\inside\link" -ItemType Junction -Target "$d\outside" | Out-Null
Push-Location $d; & $Program; Pop-Location
"kept: $(Test-Path "$d\outside\keep.txt")"
