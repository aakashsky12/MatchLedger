@echo off
setlocal
cd /d "%~dp0"
docker info >nul 2>&1 || goto failed
if not exist "models" mkdir models
if not exist "models\invoice.gguf" (
  echo Downloading a 491 MB local model from Hugging Face. Invoices stay on this computer.
  curl.exe --fail --location --retry 2 --output "models\invoice.part" "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf" || goto failed
  powershell.exe -NoProfile -Command "if ((Get-FileHash -LiteralPath 'models\invoice.part' -Algorithm SHA256).Hash -ne '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db') {exit 1}" || goto failed
  ren "models\invoice.part" invoice.gguf || goto failed
)
powershell.exe -NoProfile -Command "if ((Get-FileHash -LiteralPath 'models\invoice.gguf' -Algorithm SHA256).Hash -ne '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db') {exit 1}" || goto failed
for /f %%I in ('powershell.exe -NoProfile -Command "[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')"') do set "PREVIEW_SECRET=%%I"
if not defined PREVIEW_SECRET goto failed
docker compose -p matchledger-preview -f preview.yaml -f ai.yaml up -d --build --wait || goto failed
start "" "http://127.0.0.1:8010/"
exit /b 0
:failed
echo AI startup stopped. Check Docker Desktop, download and model checksum. Start-MatchLedger.cmd runs without AI.
pause
exit /b 1
