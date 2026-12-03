@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0INICIAR_SEGURO.ps1"
if errorlevel 1 echo Nao foi possivel iniciar a aplicacao. Verifica a mensagem acima.
pause
