# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
#
# Runs the kit's examples, the guide's programs and the longer tests.   examples.ps1 -Folder DIR -Seconds N
param([string]$Folder,[int]$Seconds=60)
$ErrorActionPreference='Continue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
$w="$Folder\work"; Remove-Item $w -Recurse -Force -EA 0; New-Item $w -ItemType Directory | Out-Null; Set-Location $w
function Say($n,$good,$more){ "$(if($good){'ok  '}else{'FAIL'}) $n $more" }
$o=& "$Folder\hello.exe" 'two words' 'căsuță'; Say 'hello: arguments' (($o -join '|') -eq 'Hello from Rattle|argument 1: two words|argument 2: căsuță') 
$o=& "$Folder\guide1.exe" Ana; Say 'guide: first program' ($o -eq 'Hello, Ana!')
$env:RATTLE_TEST='value 7'; $o=& "$Folder\everyday.exe" 'two words' 'căsuță'; Say 'everyday' ($LASTEXITCODE -eq 0) "$(($o|?{$_ -like 'ok*'}).Count) checks"
& "$Folder\everyday.exe" panic 2>$null; Say 'a panic exits with 101' ($LASTEXITCODE -eq 101)
& "$Folder\exit42.exe"; Say 'exit status' ($LASTEXITCODE -eq 42)
$o=& "$Folder\run_program.exe" cmd /c exit 7; Say 'run_program' ($LASTEXITCODE -eq 7) $o
$o=& "$Folder\https_get.exe" example.com /; Say 'https_get example.com' ($LASTEXITCODE -eq 0 -and ($o -join '') -match 'Example Domain') $o[0]
$o=& "$Folder\https_get.exe" expired.badssl.com / 2>&1; Say 'https_get refuses an expired certificate' ($LASTEXITCODE -eq 1 -and "$o" -match '12175') $o
$p=Start-Process "$Folder\web_server.exe" 8123 -PassThru -NoNewWindow; $null=$p.Handle; Start-Sleep 2
$good=0; $c=New-Object Net.WebClient; 1..2000 | %{ try { if($c.DownloadString('http://127.0.0.1:8123/') -match 'Hello from Rattle'){$good++} } catch {} }
Say 'web_server: 2,000 visits' ($good -eq 2000) $good
$j=1..8 | %{ Start-Job { $n=0; $c=New-Object Net.WebClient; 1..400 | %{ try { if($c.DownloadString('http://127.0.0.1:8123/') -match 'Rattle'){$n++} } catch {} }; $n } }; $n=($j | Receive-Job -Wait | Measure-Object -Sum).Sum
$p.Refresh(); Say 'web_server: 8 visitors at once, 3,200 visits, less than 150 MB reserved' ($n -eq 3200 -and $p.PrivateMemorySize64 -lt 150MB) "$n, memory $([int]($p.PrivateMemorySize64/1MB)) MB, handles $($p.HandleCount)"; $p.Kill()
$p=Start-Process "$Folder\guide2.exe" -PassThru -NoNewWindow; Start-Sleep 1; Say 'guide: server' ((New-Object Net.WebClient).DownloadString('http://127.0.0.1:8080/') -eq 'hello'); $p.Kill()
$p=Start-Process "$Folder\clicks.exe" --auto -PassThru -Wait; Say 'clicks: window, 3 clicks, timer' ($p.ExitCode -eq 3)
$p=Start-Process "$Folder\notes.exe" --auto -PassThru -Wait -WorkingDirectory $w; Say 'notes: text box, button, file' ($p.ExitCode -eq 0 -and [IO.File]::ReadAllText("$w\notes.txt") -eq 'typed by a test: ăîșț €')
$o=& "$Folder\with_c.exe"; Say 'with_c: a DLL in C that calls back' (($o -join '|') -eq '[21, 31, 12, 45, 65, 7, 88, 98]|8 numbers, 45.875 on average, 98 the largest') ($o -join ' ')
$o=@(& "$Folder\enum_windows.exe"); Say 'enum_windows: Windows calls back' ($LASTEXITCODE -eq 0 -and $o[0] -match 'windows') "$($o[0])"
$o=& "$PSScriptRoot\paths.ps1" -Program "$Folder\paths.exe"; $t=$o -join '|'; Say 'paths: none leads out of the folder, and links are kept apart' (($o|?{$_ -match '^(hidden dots|stream|share //)' -and $_ -notmatch 'error'}).Count -eq 0 -and $t -match 'inside/link link: true' -and $t -match 'inside/folder link: false, folder: true' -and $t -match 'remove inside: true\|inside is left: false\|outside/keep.txt is left: true\|kept: True')
$q=Start-Process "$Folder\soak.exe" $Seconds -PassThru -NoNewWindow -RedirectStandardOutput "$w\soak.txt"; $null=$q.Handle; $m=@()
while(-not $q.WaitForExit([int]($Seconds*1000/8))){ $q.Refresh(); $m+="$([int]($q.PrivateMemorySize64/1MB))MB/$([int]($q.VirtualMemorySize64/1MB))v/$($q.HandleCount)h/$($q.Threads.Count)t" }
Say 'soak' ($q.ExitCode -eq 0) "$(Get-Content "$w\soak.txt" -Raw) $($m -join ' ')"
"$((Get-CimInstance Win32_OperatingSystem).Caption) $([Environment]::OSVersion.Version) · $((Get-CimInstance Win32_Processor | select -First 1).Name)"
