# Quita la tarea "Respaldos ENA" y detiene la app (ya no arrancara sola).
$ErrorActionPreference = "Stop"

$esAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $esAdmin) {
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

$app   = Join-Path $PSScriptRoot "app.py"
$tarea = "Respaldos ENA"

try {
    if (Get-ScheduledTask -TaskName $tarea -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $tarea -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $tarea -Confirm:$false
        Write-Host "Tarea '$tarea' eliminada."
    } else {
        Write-Host "La tarea '$tarea' no existia."
    }
    Get-CimInstance Win32_Process | Where-Object {
        $_.CommandLine -and $_.CommandLine.IndexOf($app, [StringComparison]::OrdinalIgnoreCase) -ge 0
    } | ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "App detenida (PID $($_.ProcessId))."
    }
    Write-Host ""
    Write-Host "Listo. Los respaldos automaticos ya no se ejecutaran hasta que vuelvas a instalar el servicio." -ForegroundColor Yellow
}
catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
}
Write-Host ""
Read-Host "Presiona Enter para cerrar"
