@echo off
setlocal
cd /d "%~dp0"
if not exist "preview.yaml" goto failed
docker info >nul 2>&1 || goto failed
for /f %%I in ('powershell.exe -NoProfile -Command "[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')"') do set "PREVIEW_SECRET=%%I"
if not defined PREVIEW_SECRET goto failed
docker compose -p matchledger-preview -f preview.yaml up -d --build --wait || goto failed
start "" "http://127.0.0.1:8010/"
exit /b 0
:failed
echo Check that you extracted the entire ZIP and Docker Desktop is running. See the error above.
pause
exit /b 1
