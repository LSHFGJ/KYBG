$ErrorActionPreference = 'Stop'
$script:children = @{}
$script:owned = @()

function Quote-Arg([string]$Value) {
    return '"' + ($Value -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

function Start-Owned([string]$File, [string[]]$Arguments, [bool]$RedirectInput = $false) {
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = $File
    $info.Arguments = ($Arguments | ForEach-Object { Quote-Arg $_ }) -join ' '
    $info.UseShellExecute = $false
    $info.RedirectStandardInput = $RedirectInput
    $info.CreateNoWindow = $RedirectInput
    $process = [Diagnostics.Process]::Start($info)
    if (-not $process) { throw "Could not start $File" }
    $script:owned += $process
    return $process
}

function Remember-Children {
    if (-not $script:gui) { return }
    foreach ($child in @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $($script:gui.Id) AND Name = 'kybg-recorder.exe'")) {
        if ($child.ExecutablePath -and $child.ExecutablePath -ieq $script:recorderPath) {
            $key = "$($child.ProcessId):$($child.CreationDate.Ticks)"
            $script:children[$key] = $child
        }
    }
}

function Assert-NoForeignGame {
    foreach ($game in @(Get-CimInstance Win32_Process -Filter "Name = 'TslGame.exe'")) {
        $ownedTarget = $script:target -and $game.ProcessId -eq $script:target.Id -and
            $game.ExecutablePath -and $game.ExecutablePath -ieq $script:targetPath
        if (-not $ownedTarget) { throw 'An unowned TslGame.exe is running; automatic discovery is unsafe.' }
    }
}

function Wait-Until([string]$Description, [scriptblock]$Condition, [int]$Seconds = 30) {
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while ($watch.Elapsed.TotalSeconds -lt $Seconds) {
        Remember-Children
        Assert-NoForeignGame
        if ($script:gui) {
            $script:gui.Refresh()
            if ($script:gui.HasExited) { throw "Desktop exited while waiting for $Description." }
        }
        foreach ($process in @($script:target, $script:control)) {
            if (-not $process -or ($process -eq $script:target -and $script:targetExitExpected)) { continue }
            $process.Refresh()
            if ($process.HasExited) { throw "A stimulus exited while waiting for $Description." }
        }
        if (& $Condition) { return }
        Start-Sleep -Milliseconds 200
    }
    throw "Timed out waiting for $Description."
}

function Get-Records {
    $directory = Join-Path $script:recordings '.kybg\records'
    if (-not (Test-Path -LiteralPath $directory)) { return @() }
    return @(Get-ChildItem -LiteralPath $directory -Filter '*.json' -File | ForEach-Object {
        Get-Content -LiteralPath $_.FullName -Raw | ConvertFrom-Json
    } | Where-Object { $_.state -eq 'published' })
}

function Invoke-Checked([string]$File, [string[]]$Arguments, [int]$Seconds = 120) {
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = $File
    $info.Arguments = ($Arguments | ForEach-Object { Quote-Arg $_ }) -join ' '
    $info.WorkingDirectory = $script:repo
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $process = [Diagnostics.Process]::Start($info)
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($Seconds * 1000)) {
            $process.Kill()
            [void]$process.WaitForExit(3000)
            throw "Command timed out: $File"
        }
        $result = $stdout.GetAwaiter().GetResult()
        $errorText = $stderr.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) { throw "Command failed ($($process.ExitCode)): $File`n$errorText`n$result" }
        return $result
    } finally { $process.Dispose() }
}

function Stop-Owned {
    $errors = New-Object System.Collections.Generic.List[string]
    try { Remember-Children } catch { $errors.Add($_.Exception.Message) }
    if ($script:controlRecorder) {
        try { $script:controlRecorder.StandardInput.Close() } catch { $errors.Add($_.Exception.Message) }
    }
    foreach ($process in @($script:owned | Where-Object { $_ })) {
        try {
            $process.Refresh()
            if (-not $process.HasExited) {
                [void]$process.CloseMainWindow()
                if (-not $process.WaitForExit(10000)) {
                    $process.Kill()
                    if (-not $process.WaitForExit(3000)) { throw 'Process did not exit.' }
                }
            }
        } catch { $errors.Add($_.Exception.Message) }
    }
    foreach ($child in $script:children.Values) {
        try {
            $current = Get-CimInstance Win32_Process -Filter "ProcessId = $($child.ProcessId)"
            if ($current -and $current.CreationDate -eq $child.CreationDate -and $current.ExecutablePath -ieq $script:recorderPath) {
                $process = Get-Process -Id $child.ProcessId -ErrorAction Stop
                $process.Kill()
                if (-not $process.WaitForExit(3000)) { throw 'Recorder did not exit.' }
            }
        } catch { $errors.Add($_.Exception.Message) }
    }
    return @($errors)
}
