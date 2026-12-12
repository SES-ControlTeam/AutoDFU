@echo off
rem AutoDFU installer for Windows. Options are passed on to install.ps1 (-Tray, -Uninstall, -CubeIDE <dir>, -Yes).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set RC=%ERRORLEVEL%
if /i not "%AUTODFU_NO_PAUSE%"=="1" pause
exit /b %RC%
