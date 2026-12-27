@echo off
setlocal
pushd "%~dp0" || exit /b 1
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -File ".\setup.ps1" gui
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
popd
exit /b %rc%
