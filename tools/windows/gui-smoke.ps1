param(
    [string]$BinDir = 'dist'
)

$ErrorActionPreference = 'Stop'
$guiProcesses = [System.Collections.Generic.List[object]]::new()
$recorders = [System.Collections.Generic.List[object]]::new()
$timeoutSeconds = 12

function Get-RecorderChildren {
    param([int]$ParentId)
    $filter = "ParentProcessId = $ParentId AND Name = 'kybg-recorder.exe'"
    @(Get-CimInstance Win32_Process -Filter $filter | Where-Object {
        $_.ExecutablePath -and $_.ExecutablePath -ieq $recorderPath
    })
}

function Remember-Recorders {
    param([int]$ParentId)
    foreach ($child in @(Get-RecorderChildren $ParentId)) {
        if (-not @($recorders | Where-Object { $_.ProcessId -eq $child.ProcessId -and $_.CreationDate -eq $child.CreationDate }).Count) {
            $recorders.Add($child)
        }
    }
}

function Start-Gui {
    $process = Start-Process -FilePath $guiPath -ArgumentList @('--pipe-name', $pipeName) -PassThru
    $guiProcesses.Add($process)
    return $process
}

function Wait-ForWindow {
    param($Process)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt $timeoutSeconds) {
        Remember-Recorders $Process.Id
        $Process.Refresh()
        if ($Process.HasExited) { throw 'GUI exited before showing a window.' }
        if ($Process.MainWindowHandle -ne [IntPtr]::Zero) { return }
        Start-Sleep -Milliseconds 100
    }
    throw 'GUI window did not appear.'
}

function Wait-ForRecorder {
    param($Process)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt $timeoutSeconds) {
        Remember-Recorders $Process.Id
        if ($recorders.Count -gt 1) { throw 'More than one recorder started.' }
        if ($recorders.Count -eq 1) { return }
        $Process.Refresh()
        if ($Process.HasExited) { throw 'GUI exited before recorder startup.' }
        Start-Sleep -Milliseconds 100
    }
    throw 'Recorder did not start.'
}

function Assert-Idle {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $guiPath
    $start.Arguments = "--status --pipe-name $pipeName"
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $start
    try {
        if (-not $process.Start()) { throw 'Recorder status failed to start.' }
        $output = $process.StandardOutput.ReadToEndAsync()
        $errorOutput = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(5000)) {
            try { $process.Kill(); [void]$process.WaitForExit(1000) } catch { }
            throw 'Recorder status timed out.'
        }
        if ($process.ExitCode -ne 0) { throw 'Recorder status failed.' }
        $status = $output.GetAwaiter().GetResult() | ConvertFrom-Json
    } finally {
        $process.Dispose()
    }
    if ($status.state -ne 'idle' -or $null -ne $status.sessionId) {
        throw 'Recorder status was unexpected.'
    }
}

function Wait-ForIdle {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt $timeoutSeconds) {
        try { Assert-Idle; return } catch { }
        Start-Sleep -Milliseconds 100
    }
    throw 'Recorder did not become idle.'
}

function Close-Gui {
    param($Process)
    $Process.Refresh()
    if ($Process.HasExited -or -not $Process.CloseMainWindow()) { throw 'GUI close request failed.' }
    if (-not $Process.WaitForExit($timeoutSeconds * 1000)) { throw 'GUI did not exit.' }
    if ($Process.ExitCode -ne 0) { throw 'GUI exited with an error.' }
}

function Assert-RecorderAlive {
    param($Recorder)
    $current = Get-CimInstance Win32_Process -Filter "ProcessId = $($Recorder.ProcessId)"
    if (-not $current -or $current.CreationDate -ne $Recorder.CreationDate -or $current.ExecutablePath -ine $recorderPath) {
        throw 'Recorder did not remain running.'
    }
}

function Assert-NoNewRecorder {
    param($Process)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalMilliseconds -lt 1500) {
        Remember-Recorders $Process.Id
        if ($recorders.Count -ne 1) { throw 'A second recorder started.' }
        $Process.Refresh()
        if ($Process.HasExited) { throw 'GUI exited unexpectedly.' }
        Start-Sleep -Milliseconds 100
    }
}

function Stop-OwnedProcesses {
    $clean = $true
    foreach ($process in $guiProcesses) {
        try { Remember-Recorders $process.Id } catch { $clean = $false }
        try {
            $process.Refresh()
            if (-not $process.HasExited) {
                $process.Kill()
                if (-not $process.WaitForExit(3000)) { $clean = $false }
            }
        } catch { $clean = $false }
        try { Remember-Recorders $process.Id } catch { $clean = $false }
    }
    foreach ($recorder in $recorders) {
        try {
            $current = Get-CimInstance Win32_Process -Filter "ProcessId = $($recorder.ProcessId)"
            if ($current -and $current.CreationDate -eq $recorder.CreationDate -and $current.ExecutablePath -ieq $recorderPath) {
                $owned = Get-Process -Id $recorder.ProcessId -ErrorAction Stop
                $owned.Kill()
                if (-not $owned.WaitForExit(3000)) { $clean = $false }
            }
        } catch { $clean = $false }
    }
    return $clean
}

$success = $false
$clean = $false
$stage = 'setup'
try {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw 'Windows is required.' }
    $directory = (Resolve-Path -LiteralPath $BinDir).ProviderPath
    $guiPath = Join-Path $directory 'kybg.exe'
    $recorderPath = Join-Path $directory 'kybg-recorder.exe'
    if (-not (Test-Path -LiteralPath $guiPath -PathType Leaf) -or -not (Test-Path -LiteralPath $recorderPath -PathType Leaf)) {
        throw 'Built executables are required.'
    }
    $pipeName = 'kybg-smoke-' + [Guid]::NewGuid().ToString('N')
    $stage = 'first launch'
    $first = Start-Gui
    Wait-ForWindow $first
    Wait-ForRecorder $first
    $stage = 'first status'
    Wait-ForIdle
    Assert-NoNewRecorder $first
    $stage = 'first close'
    Close-Gui $first
    Assert-RecorderAlive $recorders[0]
    $stage = 'relaunch'
    $second = Start-Gui
    Wait-ForWindow $second
    Assert-NoNewRecorder $second
    Assert-RecorderAlive $recorders[0]
    $stage = 'second status'
    Wait-ForIdle
    $stage = 'second close'
    Close-Gui $second
    Assert-RecorderAlive $recorders[0]
    $success = $true
} catch {
} finally {
    $clean = Stop-OwnedProcesses
}
if (-not $success -or -not $clean) {
    if ($success) { $stage = 'cleanup' }
    [Console]::Error.WriteLine("GUI lifecycle smoke failed: $stage.")
    exit 1
}
Write-Output 'GUI lifecycle smoke passed.'
