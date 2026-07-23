@echo off
setlocal
cd /d "%~dp0"

py -3 -c "import flask, requests" >nul 2>nul
if not errorlevel 1 (
  py -3 rp_arena.py %*
  goto :end
)

python -c "import flask, requests" >nul 2>nul
if not errorlevel 1 (
  python rp_arena.py %*
  goto :end
)

echo.
echo Python 3 and RP Arena dependencies were not found.
echo Run install-and-start.bat first.
pause

:end
endlocal
