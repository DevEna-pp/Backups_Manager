# Deja "Respaldos ENA" ejecutandose 24/7 como tarea programada de Windows.
# Arranca con el servidor (aunque nadie inicie sesion) y se relanza sola si se cae.
$ErrorActionPreference = "Stop"

# 1) Pedir permisos de administrador si hacen falta
$esAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $esAdmin) {
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

$dir   = $PSScriptRoot
$py    = Join-Path $dir "venv\Scripts\python.exe"
$app   = Join-Path $dir "app.py"
$logs  = Join-Path $dir "logs"
$log   = Join-Path $logs "app.log"
$tarea = "Respaldos ENA"
$puerto = 8000

try {
    Write-Host ""
    Write-Host "Respaldos ENA - instalacion 24/7" -ForegroundColor Cyan
    Write-Host "Carpeta: $dir"
    Write-Host ""

    # 2) Comprobaciones previas
    if (-not (Test-Path $py))  { throw "No se encontro el entorno de Python ($py). Ejecuta primero instalar.bat." }
    if (-not (Test-Path (Join-Path $dir ".env"))) { throw "Falta el archivo .env. Ejecuta primero instalar.bat." }
    # El venv copiado de otro equipo apunta a un Python que aqui no existe: se detecta antes de crear la tarea
    $prueba = Start-Process -FilePath $py -ArgumentList "--version" -Wait -PassThru -WindowStyle Hidden
    if ($prueba.ExitCode -ne 0) {
        throw "El entorno de Python (carpeta venv) no funciona en este equipo; seguramente se copio de otro. Borra la carpeta venv y ejecuta instalar.bat."
    }
    New-Item -ItemType Directory -Force -Path $logs | Out-Null

    # 3) Quitar la tarea anterior y cualquier instancia abierta a mano (dos instancias duplicarian los respaldos)
    if (Get-ScheduledTask -TaskName $tarea -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $tarea -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $tarea -Confirm:$false
        Write-Host "Tarea anterior eliminada."
    }
    Get-CimInstance Win32_Process | Where-Object {
        $_.CommandLine -and $_.CommandLine.IndexOf($app, [StringComparison]::OrdinalIgnoreCase) -ge 0
    } | ForEach-Object {
        Write-Host "Cerrando una instancia que estaba abierta (PID $($_.ProcessId))."
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 2

    $ocupado = Get-NetTCPConnection -LocalPort $puerto -State Listen -ErrorAction SilentlyContinue
    if ($ocupado) {
        throw "El puerto $puerto lo esta usando otro programa (PID $($ocupado[0].OwningProcess)). Cierralo e intenta de nuevo."
    }

    # 4) Crear la tarea: sin limite de tiempo, un solo proceso a la vez y revision cada 10 minutos
    $cmdArgs  = "/c `"`"$py`" -u `"$app`" >> `"$log`" 2>&1`""
    $accion   = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $cmdArgs -WorkingDirectory $dir
    $alIniciar = New-ScheduledTaskTrigger -AtStartup
    $revision  = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 10) -RepetitionDuration (New-TimeSpan -Days 3650)
    $ajustes  = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
                  -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable `
                  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

    Register-ScheduledTask -TaskName $tarea -Action $accion -Trigger @($alIniciar, $revision) -Settings $ajustes `
        -User "SYSTEM" -RunLevel Highest -Description "Respaldos ENA: gestor de respaldos de bases de datos (24/7)" | Out-Null
    Start-ScheduledTask -TaskName $tarea
    Write-Host "Tarea '$tarea' creada e iniciada."

    # 5) Esperar a que la app quede escuchando (maximo 30 s). Si el proceso se cierra antes, se corta la espera.
    Write-Host "Esperando a que la app arranque" -NoNewline
    $listo = $false
    for ($i = 1; $i -le 30; $i++) {
        Start-Sleep -Seconds 1
        Write-Host "." -NoNewline
        if (Get-NetTCPConnection -LocalPort $puerto -State Listen -ErrorAction SilentlyContinue) { $listo = $true; break }
        if ($i -ge 6 -and (Get-ScheduledTask -TaskName $tarea).State -ne "Running") { break }
    }
    Write-Host ""

    if (-not $listo) {
        $estado = (Get-ScheduledTask -TaskName $tarea).State
        $info = Get-ScheduledTaskInfo -TaskName $tarea
        Write-Host ""
        Write-Host "La app no quedo escuchando en el puerto $puerto." -ForegroundColor Yellow
        Write-Host ("Estado de la tarea: {0}   Resultado: {1}" -f $estado, $info.LastTaskResult)
        if (Test-Path $log) {
            Write-Host "--- ultimas lineas de $log ---"
            Get-Content $log -Tail 25
            Write-Host "--- fin ---"
        } else {
            Write-Host "No se creo el archivo ${log}; la tarea no llego a ejecutar Python."
        }
    }

    # 6) Firewall (opcional)
    Write-Host ""
    $resp = Read-Host "Abrir el puerto $puerto en el firewall solo para la red local? (S/N)"
    if ($resp -match '^[sSyY]') {
        if (-not (Get-NetFirewallRule -DisplayName "Respaldos ENA $puerto" -ErrorAction SilentlyContinue)) {
            New-NetFirewallRule -DisplayName "Respaldos ENA $puerto" -Direction Inbound -Protocol TCP -LocalPort $puerto -RemoteAddress LocalSubnet -Action Allow | Out-Null
        }
        Write-Host "Puerto $puerto abierto para la red local."
    }

    Write-Host ""
    if ($listo) {
        Write-Host "LISTO: la app esta corriendo y arrancara sola con el servidor." -ForegroundColor Green
        $ips = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" }
        foreach ($ip in $ips) { Write-Host ("  http://{0}:{1}" -f $ip.IPAddress, $puerto) }
    } else {
        Write-Host "La tarea quedo creada, pero la app no arranco. Revisa el mensaje de arriba." -ForegroundColor Yellow
    }
    Write-Host "Registro de la app: $log"
}
catch {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
}
Write-Host ""
Read-Host "Presiona Enter para cerrar"
