@echo off
REM Launches the stick with ExecutionPolicy Bypass for this process only.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0RescueStick.ps1" %*
