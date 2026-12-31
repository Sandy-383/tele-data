# Runs a second Cloudflare Tunnel on the server laptop, next to an existing one.
# It has its own program copy, folder and startup task, and does not touch the
# existing "cloudflared" service. Run it again to change the token or update.
#
#   powershell -ExecutionPolicy Bypass -File setup_tunnel.ps1
#   powershell -ExecutionPolicy Bypass -File setup_tunnel.ps1 -Remove
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$task = 'AMS2 Tunnel'
$dir = Join-Path $env:ProgramData 'AMS2Tunnel'
$exe = Join-Path $dir 'cloudflared.exe'

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'Open PowerShell with "Run as administrator" and try again.' -ForegroundColor Yellow
    exit 1
}

function Stop-Ams2Tunnel {
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $task
        Start-Sleep -Seconds 2
    }
    # only our own copy, never the one another tunnel uses
    Get-Process cloudflared -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } | Stop-Process -Force
}

if ($Remove) {
    Stop-Ams2Tunnel
    Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
    if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
    Write-Host 'The AMS2 tunnel was removed from this laptop.'
    exit 0
}

$pasted = Read-Host 'Paste the install command (or the token) from the NEW tunnel'
$match = [regex]::Match($pasted, 'eyJ[A-Za-z0-9+/=_-]{50,}')
if (-not $match.Success) {
    Write-Host 'No token found. It is the long text that starts with eyJ.' -ForegroundColor Yellow
    exit 1
}

Stop-Ams2Tunnel
New-Item -ItemType Directory -Force $dir | Out-Null
# the token controls the tunnel, so only administrators and Windows may read it
icacls $dir /inheritance:r /grant '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not protect the folder.' }

Write-Host 'Downloading cloudflared from Cloudflare...'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Invoke-WebRequest 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe' -OutFile $exe -UseBasicParsing

[IO.File]::WriteAllText("$dir\token.txt", $match.Value)
# an own config file keeps it from reading the other tunnel's settings
[IO.File]::WriteAllText("$dir\config.yml", "no-autoupdate: true`n")

$arguments = "tunnel --config `"$dir\config.yml`" --logfile `"$dir\tunnel.log`" run --token-file `"$dir\token.txt`""
$action = New-ScheduledTaskAction -Execute $exe -Argument $arguments
$trigger = New-ScheduledTaskTrigger -AtStartup
$who = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
$options = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $who -Settings $options -Force | Out-Null
if (Test-Path "$dir\tunnel.log") { Remove-Item "$dir\tunnel.log" }
Start-ScheduledTask -TaskName $task

$connected = $false
for ($i = 0; $i -lt 30 -and -not $connected; $i++) {
    Start-Sleep -Seconds 1
    $connected = (Test-Path "$dir\tunnel.log") -and (Select-String -Path "$dir\tunnel.log" -Pattern 'Registered tunnel connection' -Quiet)
}
if ($connected) {
    Write-Host 'Connected. The tunnel also starts by itself after a reboot.' -ForegroundColor Green
} else {
    Write-Host "Not connected yet. Last lines of $dir\tunnel.log:" -ForegroundColor Yellow
    if (Test-Path "$dir\tunnel.log") { Get-Content "$dir\tunnel.log" -Tail 8 }
}
