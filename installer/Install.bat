@echo off
title ETS2 Archipelago installer
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0files\install.ps1" %*
if errorlevel 1 echo Something went wrong. See "Installation manual.html" for the manual steps.
echo.
pause
