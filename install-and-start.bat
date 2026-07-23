@echo off
setlocal
cd /d "%~dp0"

py -3 -m pip install -r requirements.txt
if not errorlevel 1 goto :start

python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Dependency installation failed. Install Python 3.9+ and enable Add Python to PATH.
  pause
  goto :end
)

:start
call "%~dp0start-rp-arena.bat" %*

:end
endlocal
