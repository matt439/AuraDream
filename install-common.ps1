# Shared Windows PowerShell 5.1 helpers for install.ps1 and update.ps1.
# Pure ASCII and CRLF only; dot-sourced from $PSScriptRoot by both scripts.

# Windows PowerShell 5.1 turns a native program's stderr into errors, which
# 'Stop' would make fatal: native calls run under 'Continue' and are judged
# by their exit code.
function Invoke-Capture([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        # A stderr line arrives as an ErrorRecord; under PowerShell 5.1 "$_" of a
        # blank one is "System.Management.Automation.RemoteException", so the
        # line is its message (DEV#69).
        $lines = & $Exe @Arguments 2>&1 | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { "$_" }
        }
        $code = $LASTEXITCODE
    } catch {
        $lines = @("$_")
        $code = 1
    } finally {
        $ErrorActionPreference = $old
    }
    if ($null -eq $code) { $code = 0 }
    return [pscustomobject]@{ Code = $code; Text = (@($lines) -join "`n") }
}

# One argument quoted for a Windows command line (the C runtime's rules).
function ConvertTo-Argument([string]$Value) {
    if ($Value -ne '' -and $Value -notmatch '[\s"]') { return $Value }
    $escaped = $Value -replace '(\\*)"', '$1$1\"'
    $escaped = $escaped -replace '(\\+)$', '$1$1'
    return '"' + $escaped + '"'
}

# A program that talks to you (progress, prompts): started on this console
# directly, not through a PowerShell pipe, so its output is never mistaken for
# this function's result.
function Invoke-Live([string]$Exe, [string[]]$Arguments) {
    try {
        $argLine = (@($Arguments) | ForEach-Object { ConvertTo-Argument $_ }) -join ' '
        $start = @{ FilePath = $Exe; NoNewWindow = $true; PassThru = $true; WorkingDirectory = (Get-Location).Path }
        if ($argLine) { $start.ArgumentList = $argLine }
        $process = Start-Process @start
        $null = $process.Handle   # held now, or 5.1 can lose the exit code
        $process.WaitForExit()
        return [int]$process.ExitCode
    } catch {
        Write-Host "  Could not run ${Exe}: $($_.Exception.Message)"
        return 1
    }
}

# The server's own second-launch test (backend/server_probe.py): something
# listens on the port, and its page has AuraDream's title. Never through a
# proxy, which would answer for loopback in AuraDream's place.
function Test-AuraDreamAt([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $connect = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
        if (-not $connect.AsyncWaitHandle.WaitOne(1000) -or -not $client.Connected) { return 'free' }
        $client.EndConnect($connect)
    } catch {
        return 'free'
    } finally {
        $client.Close()
    }
    try {
        $scheme = if ($env:AURADREAM_SSL_CERTFILE) { 'https' } else { 'http' }
        $request = [System.Net.WebRequest]::Create("${scheme}://127.0.0.1:$Port/")
        $request.Proxy = $null
        $request.AllowAutoRedirect = $false
        $request.Timeout = 2000
        $response = $request.GetResponse()
        try {
            $reader = New-Object System.IO.StreamReader ($response.GetResponseStream())
            $page = $reader.ReadToEnd()
        } finally { $response.Close() }
        if ($page -match '<title>AuraDream</title>') { return 'auradream' }
    } catch {
        if ($env:AURADREAM_SSL_CERTFILE) {
            $failure = $_.Exception
            while ($null -ne $failure) {
                # An HTTP error response completed TLS verification too.
                if ($failure -is [System.Net.WebException] -and
                    $failure.Status -eq [System.Net.WebExceptionStatus]::ProtocolError -and
                    $failure.Response -is [System.Net.HttpWebResponse]) {
                    $failure.Response.Close()
                    return 'other'
                }
                $failure = $failure.InnerException
            }
            # TCP connected, but a timeout or another incomplete HTTPS probe
            # cannot establish that the listener is safe to update under.
            return 'tls_unverified'
        }
    }
    return 'other'
}

# Programs running from this folder's .venv (AuraDream on another port, or a
# command such as generate).
function Get-VenvProcesses([string]$Root) {
    $venvDir = Join-Path $Root '.venv'
    try {
        return @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop | Where-Object {
            $_.ExecutablePath -and $_.ExecutablePath.StartsWith($venvDir + '\', [StringComparison]::OrdinalIgnoreCase)
        })
    } catch { return @() }
}

function Format-VenvProcessList([object[]]$Processes) {
    return ($Processes | ForEach-Object {
        $cmd = $null
        if ($_.PSObject.Properties['CommandLine']) { $cmd = $_.CommandLine }
        if ($cmd) { "$($_.Name) (process $($_.ProcessId)): $cmd" } else { "$($_.Name) (process $($_.ProcessId))" }
    }) -join ', '
}

# Folders where uv lands when this window's PATH predates its install (DEV#67).
function Get-UvFallbackDirs {
    $dirs = @()
    if ($env:USERPROFILE) { $dirs += (Join-Path $env:USERPROFILE '.local\bin') }
    if ($env:LOCALAPPDATA) { $dirs += (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links') }
    return $dirs
}

# The default database, as backend/legacy_names.py chooses it: auradream.db,
# or local-diffusion.db while that is the only one; AURADREAM_DB_PATH wins.
# As backend/config.py reads it: ~ is the user's folder, and a relative path
# is the project folder's, never this window's current folder (DEV#68).
function Resolve-AuraDreamDbPath([string]$Root) {
    if ($env:AURADREAM_DB_PATH) {
        $db = [Environment]::ExpandEnvironmentVariables($env:AURADREAM_DB_PATH)
        if ($db -eq '~' -or $db -like '~\*' -or $db -like '~/*') { $db = $env:USERPROFILE + $db.Substring(1) }
        if (-not [IO.Path]::IsPathRooted($db)) { $db = Join-Path $Root $db }
        return $db
    }
    $db = Join-Path $Root 'auradream.db'
    $legacy = Join-Path $Root 'local-diffusion.db'
    if (-not (Test-Path -LiteralPath $db) -and (Test-Path -LiteralPath $legacy)) { return $legacy }
    return $db
}
