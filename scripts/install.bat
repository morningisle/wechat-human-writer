@echo off
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
set CODE=%ERRORLEVEL%
echo.
if not "%CODE%"=="0" (
  echo 安装未完成，请把上面的提示发给帮你装的人。
)
pause
exit /b %CODE%