param(
    [string]$BinDir = 'dist',
    [string]$WorkRoot = ([IO.Path]::GetTempPath()),
    [string]$StimulusExe = '',
    [string]$Bun = 'bun.exe',
    [string]$Ffmpeg = 'ffmpeg.exe',
    [string]$Ffprobe = 'ffprobe.exe'
)

. (Join-Path $PSScriptRoot 'support.ps1')
$script:repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$stage = 'setup'
$failure = $null
$script:gui = $null
$script:target = $null
$script:control = $null
$script:controlRecorder = $null
$script:workerKey = ''
$oldFfmpeg = $env:FFMPEG
$oldFfprobe = $env:FFPROBE
$script:targetExitExpected = $false
$script:targetPath = ''
$script:recorderPath = ''
$script:run = $null
$script:pipe = 'kybg-acceptance-' + [Guid]::NewGuid().ToString('N')

function Write-Evidence([string]$Message) {
    $line = '{0} {1}' -f (Get-Date -Format o), $Message
    Write-Output $line
    if ($script:run) { Add-Content -LiteralPath (Join-Path $script:run 'evidence.txt') -Value $line }
}

function Wait-Worker([string]$Previous = '') {
    Wait-Until 'a recording worker' {
        foreach ($child in @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $($script:gui.Id) AND Name = 'kybg-recorder.exe'")) {
            $key = "$($child.ProcessId):$($child.CreationDate.Ticks)"
            if ($child.ExecutablePath -ieq $script:recorderPath -and $child.CommandLine -like '* record *' -and
                $child.CommandLine -match "--pid\s+`"?$($script:target.Id)(\s|`"|$)" -and $key -ne $Previous) {
                $script:workerKey = $key
                return $true
            }
        }
        return $false
    } 45
}

function Write-ReplayInfo([string]$Path, $Data) {
    $payload = [Text.UTF8Encoding]::new($false).GetBytes(($Data | ConvertTo-Json -Compress))
    $stream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        $writer = New-Object IO.BinaryWriter($stream)
        try {
            $writer.Write([uint32]($payload.Length + 1))
            $writer.Write($payload)
            $writer.Write([byte]0)
        } finally { $writer.Dispose() }
    } finally { $stream.Dispose() }
}

function Write-Match([int]$Number, [string]$Mode, [string]$Map) {
    $folder = Join-Path $script:replays "synthetic-$Number"
    [void](New-Item -ItemType Directory -Path $folder)
    Write-Evidence "Match $Number folder created."
    Start-Sleep -Seconds 8
    Assert-NoForeignGame
    $data = @{ bIsLive = $false; bIncomplete = $false; LengthInMS = 8000; Mode = $Mode; MapName = $Map }
    Write-ReplayInfo (Join-Path $folder 'PUBG.replayinfo') $data
    Wait-Until "match $Number export" { @(Get-Records | Where-Object { $_.match }).Count -ge $Number } 45
    $match = @(Get-Records | Where-Object { $_.match -and $_.mode -eq $Mode -and $_.map -eq $Map })
    if ($match.Count -ne 1) { throw "Match $Number has missing or incorrect labels." }
    Write-Evidence "Match $Number published: $Mode / $Map."
    Wait-Worker $script:workerKey
    Write-Evidence "Match $Number ended and a new worker opened for the same target process."
}

try {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw 'Windows is required.' }
    $directory = (Resolve-Path -LiteralPath $BinDir).ProviderPath
    $guiPath = Join-Path $directory 'kybg.exe'
    $script:recorderPath = Join-Path $directory 'kybg-recorder.exe'
    foreach ($file in @($guiPath, $script:recorderPath)) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing executable: $file" }
    }
    if (-not $StimulusExe) { $go = (Get-Command go.exe -ErrorAction Stop).Source }
    else { $StimulusExe = (Resolve-Path -LiteralPath $StimulusExe -ErrorAction Stop).ProviderPath }
    $bunPath = (Get-Command $Bun -ErrorAction Stop).Source
    $env:FFMPEG = (Get-Command $Ffmpeg -ErrorAction Stop).Source
    $env:FFPROBE = (Get-Command $Ffprobe -ErrorAction Stop).Source
    Assert-NoForeignGame
    $candidateRoot = [IO.Path]::GetFullPath($WorkRoot)
    if ($candidateRoot -match '(?i)(^|[\\/])(steam|steamapps|demos)([\\/]|$)') {
        throw 'WorkRoot must be outside Steam and replay directories.'
    }
    [void](New-Item -ItemType Directory -Path $candidateRoot -Force)
    $root = (Resolve-Path -LiteralPath $candidateRoot).ProviderPath
    if ($root -match '(?i)(^|[\\/])(steam|steamapps|demos)([\\/]|$)') {
        throw 'WorkRoot must be outside Steam and replay directories.'
    }
    $script:run = Join-Path $root ('kybg-acceptance-' + [Guid]::NewGuid().ToString('N'))
    [void](New-Item -ItemType Directory -Path $script:run)
    $script:recordings = Join-Path $script:run 'recordings'
    $script:replays = Join-Path $script:run 'replays'
    $steamapps = Join-Path $script:run 'steamapps'
    $binaryDir = Join-Path $steamapps 'common\Synthetic\TslGame\Binaries\Win64'
    foreach ($path in @($script:recordings, $script:replays, $binaryDir)) { [void](New-Item -ItemType Directory -Path $path -Force) }
    $script:targetPath = Join-Path $binaryDir 'TslGame.exe'
    $controlPath = Join-Path $script:run 'control.exe'
    Write-Evidence "Evidence directory: $script:run"
    [IO.File]::WriteAllText((Join-Path $steamapps 'appmanifest_578080.acf'), '"AppState" { "appid" "578080" "installdir" "Synthetic" }')
    $stage = 'build stimulus'
    if ($StimulusExe) { Copy-Item -LiteralPath $StimulusExe -Destination $script:targetPath }
    else { [void](Invoke-Checked $go @('build', '-ldflags=-H=windowsgui', '-o', $script:targetPath, './tools/acceptance/stimulus')) }
    Copy-Item -LiteralPath $script:targetPath -Destination $controlPath
    $stage = 'desktop startup'
    Assert-NoForeignGame
    $script:gui = Start-Owned $guiPath @('--pipe-name', $script:pipe, '--recordings-dir', $script:recordings, '--replay-dir', $script:replays)
    Wait-Until 'desktop window' { $script:gui.Refresh(); $script:gui.MainWindowHandle -ne [IntPtr]::Zero } 30
    Wait-Until 'private status pipe' {
        try {
            $status = Invoke-Checked $guiPath @('--status', '--pipe-name', $script:pipe) 5 | ConvertFrom-Json
            $status.state -eq 'idle'
        } catch { $false }
    } 30
    Start-Sleep -Seconds 2
    $stage = 'stimulus startup'
    Assert-NoForeignGame
    $script:target = Start-Owned $script:targetPath @('--role', 'target', '--run-dir', $script:run)
    $script:control = Start-Owned $controlPath @('--role', 'control', '--run-dir', $script:run)
    Wait-Until 'stimulus readiness' {
        (Test-Path -LiteralPath (Join-Path $script:run 'target-ready.json')) -and
        (Test-Path -LiteralPath (Join-Path $script:run 'control-ready.json'))
    } 30
    foreach ($role in @('target', 'control')) {
        $ready = Get-Content -Raw -LiteralPath (Join-Path $script:run "$role-ready.json") | ConvertFrom-Json
        $expected = if ($role -eq 'target') { $script:target.Id } else { $script:control.Id }
        if ($ready.role -ne $role -or $ready.pid -ne $expected -or -not $ready.hwnd) { throw "Invalid $role readiness." }
        if ($role -eq 'control') { $controlHwnd = $ready.hwnd.ToString() }
    }
    Wait-Worker
    Write-Evidence 'Desktop discovered the synthetic window and started a recording worker.'
    $stage = 'positive audio control'
    $controlClip = Join-Path $script:run 'control.mp4'
    $script:controlRecorder = Start-Owned $script:recorderPath @('record', '--window', $controlHwnd, '--pid', $script:control.Id.ToString(), '--output', $controlClip, '--until-stop') $true
    Start-Sleep -Seconds 8
    $script:target.Refresh()
    $script:control.Refresh()
    $script:controlRecorder.Refresh()
    if ($script:target.HasExited -or $script:control.HasExited -or $script:controlRecorder.HasExited) { throw 'A process exited during the positive control recording.' }
    $script:controlRecorder.StandardInput.Close()
    if (-not $script:controlRecorder.WaitForExit(45000)) { throw 'Positive control recorder did not stop.' }
    if ($script:controlRecorder.ExitCode -ne 0) { throw "Positive control recorder exited with $($script:controlRecorder.ExitCode)." }
    Write-Evidence 'Positive control recorded while both stimulus processes were live.'
    $stage = 'two matches'
    Write-Match 1 'Squad' 'Erangel'
    Write-Match 2 'Duo' 'Miramar'
    Start-Sleep -Seconds 8
    $stage = 'unknown exit'
    $script:targetExitExpected = $true
    if (-not $script:target.CloseMainWindow() -or -not $script:target.WaitForExit(10000)) { throw 'Synthetic target did not exit cleanly.' }
    Wait-Until 'final session export' { @(Get-Records | Where-Object { -not $_.match }).Count -ge 1 } 45
    Start-Sleep -Seconds 3
    $records = @(Get-Records)
    $matches = @($records | Where-Object { $_.match })
    $sessions = @($records | Where-Object { -not $_.match })
    if ($matches.Count -ne 2 -or $sessions.Count -ne 1) { throw "Expected exactly two matches and one session, got $($matches.Count) and $($sessions.Count)." }
    $files = @(Get-ChildItem -LiteralPath $script:recordings -Filter '*.mp4' -File -Recurse | Where-Object { $_.FullName -notlike '*\.kybg\*' })
    if ($files.Count -ne 3) { throw "Expected exactly three exported MP4 files, got $($files.Count)." }
    $paths = @($records | ForEach-Object { Join-Path $script:recordings $_.relPath })
    if (@($paths | Select-Object -Unique).Count -ne 3 -or @($paths | Where-Object { -not (Test-Path -LiteralPath $_ -PathType Leaf) }).Count) { throw 'Published records do not identify three separate files.' }
    $script:gui.Refresh()
    if ($script:gui.HasExited) { throw 'Desktop exited before verification.' }
    $status = Invoke-Checked $guiPath @('--status', '--pipe-name', $script:pipe) 5 | ConvertFrom-Json
    if ($status.state -ne 'idle') { throw 'Private recorder status is not idle after synthetic exit.' }
    Write-Evidence 'Two labelled matches and one session published while the desktop remained live; status pipe reports idle.'
    $stage = 'media validation'
    $output = Invoke-Checked $bunPath (@((Join-Path $PSScriptRoot 'verify.ts'), '--control', $controlClip) + $paths) 180
    $output | Set-Content -LiteralPath (Join-Path $script:run 'media-validation.txt')
    Write-Evidence $output.Trim()
    $stage = 'native playback'
    $playbackResults = foreach ($path in $paths) {
        $result = Invoke-Checked (Join-Path $PSHOME 'powershell.exe') @('-NoProfile', '-NonInteractive', '-STA', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'playback.ps1'), '-Path', $path) 40
        "${path}: $($result.Trim())"
    }
    $playbackResults | Set-Content -LiteralPath (Join-Path $script:run 'playback-validation.txt')
    Write-Evidence "Native playback and seek verified for $($playbackResults.Count) clips."
    $script:gui.Refresh()
    $script:control.Refresh()
    if ($script:gui.HasExited -or $script:control.HasExited) { throw 'Desktop or control exited during media validation.' }
} catch {
    $failure = "FAIL at ${stage}: $($_.Exception.Message)"
    Write-Evidence $failure
} finally {
    $cleanupErrors = @(Stop-Owned)
    $env:FFMPEG = $oldFfmpeg
    $env:FFPROBE = $oldFfprobe
    if ($cleanupErrors.Count) {
        $failure = "Cleanup failed: $($cleanupErrors -join '; ')"
        Write-Evidence $failure
    }
}
if ($failure) { [Console]::Error.WriteLine($failure); exit 1 }
Write-Evidence 'PASS: automatic recording acceptance.'
