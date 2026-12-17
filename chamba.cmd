@echo off
setlocal
set "interactive="
pushd "%~dp0" || exit /b 1
set "COMPOSE_FILE=compose.yaml"
if not "%~2"=="" goto usage
if "%~1"=="" goto menu
if /i "%~1"=="help" goto help
if /i "%~1"=="build" goto build
if /i "%~1"=="up" goto up
if /i "%~1"=="start" goto start
if /i "%~1"=="stop" goto stop
if /i "%~1"=="status" goto status
if /i "%~1"=="logs" goto logs
goto usage

:menu
set "interactive=1"
echo.
echo   SEARCH CHAMBA  /  Docker
echo.
echo   1. Construir e iniciar
echo   2. Solo construir imagenes
echo   3. Iniciar sin reconstruir
echo   4. Detener
echo   5. Ver estado
echo   0. Salir
echo.
choice /c 123450 /n /m "Elige una opcion: "
if errorlevel 255 goto failed
if errorlevel 6 goto quit
if errorlevel 5 goto status
if errorlevel 4 goto stop
if errorlevel 3 goto start
if errorlevel 2 goto build
if errorlevel 1 goto up
goto done

:check
where docker >nul 2>&1 || (
    echo Instala Docker Desktop con Docker Compose.
    exit /b 1
)
docker compose version >nul 2>&1 || (
    echo Se necesita Docker Compose v2.24 o posterior.
    exit /b 1
)
docker info --format "{{.OSType}}" 2>nul | findstr /i linux >nul || (
    echo Abre Docker Desktop en modo Linux y espera a que arranque el motor.
    exit /b 1
)
docker compose config --quiet || exit /b 1
exit /b 0

:build
call :check || goto failed
docker compose build api web || goto failed
echo Imagenes construidas. Para iniciar usa chamba.cmd start
docker compose config --images
goto done

:up
call :check || goto failed
docker compose build api web || goto failed
goto launch

:start
call :check || goto failed
:launch
docker compose up -d --no-build --pull never api web || goto failed
echo Esperando la API y el dashboard...
powershell.exe -NoProfile -NonInteractive -Command "$end=(Get-Date).AddSeconds(90); do { try { foreach ($url in 'http://127.0.0.1:8000/openapi.json','http://127.0.0.1:3000/') { $null=Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3 -ErrorAction Stop }; exit 0 } catch { Start-Sleep -Seconds 2 } } while ((Get-Date) -lt $end); exit 1"
if errorlevel 1 (
    echo No se pudo verificar el arranque. Consulta chamba.cmd logs
    goto failed
)
echo Dashboard: http://127.0.0.1:3000
echo API:       http://127.0.0.1:8000/docs
if defined interactive start "" "http://127.0.0.1:3000"
goto done

:stop
call :check || goto failed
docker compose stop web api || goto failed
goto done

:status
call :check || goto failed
docker compose ps -a api web || goto failed
goto done

:logs
call :check || goto failed
docker compose logs --tail 80 api web || goto failed
goto done

:usage
echo Opcion desconocida.
call :instructions
goto failed

:help
call :instructions
goto done

:instructions
echo Uso: chamba.cmd [build^|up^|start^|stop^|status^|logs^|help]
echo Sin argumentos se abre el menu. up construye e inicia. start reutiliza las imagenes.
exit /b 0

:failed
echo No se completo la operacion. Revisa el mensaje anterior.
if defined interactive pause
popd
exit /b 1

:done
if defined interactive pause
:quit
popd
exit /b 0
