@echo off
rem ============================================================================
rem setup.bat: builds everything MemoryAid needs on a Windows computer
rem ============================================================================
rem Needs Python 3.12 (64-bit) from python.org and an internet connection.
rem Downloads about 1.5 GB and takes 10 to 20 minutes the first time.
rem Safe to run again: steps that are already done are checked and skipped.
rem
rem   setup.bat              do everything, then wait for a key
rem   setup.bat --no-pause   the same, without waiting at the end
rem ============================================================================
setlocal
cd /d "%~dp0"
set "PIP=-m pip install --disable-pip-version-check"
set "RPY=.venv-restore\Scripts\python.exe"

echo.
echo [1/6] Looking for Python 3.12 (64-bit)...
set "PY="
py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
if not defined PY (
    python -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo   Python 3.12 was not found. Install it from https://www.python.org/downloads/ and run setup.bat again.
    goto :failed
)
%PY% -c "import struct, sys; sys.exit(struct.calcsize('P') != 8)" || (
    echo   This Python is 32-bit. The recognition and repair libraries need the 64-bit Python 3.12.
    goto :failed
)
echo   Using: %PY%

echo.
echo [2/6] Recognition environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv || goto :failed
)
".venv\Scripts\python.exe" %PIP% -r requirements-recognition.txt -r requirements-evaluation.txt || goto :failed

echo.
echo [3/6] Photo repair environment (.venv-restore): PyTorch, CPU version...
if not exist "%RPY%" (
    %PY% -m venv .venv-restore || goto :failed
)
rem The CPU builds of PyTorch are only on PyTorch's own site. The versions must match tools\requirements-restore.txt.
"%RPY%" %PIP% torch==2.15.0+cpu torchvision==0.29.2+cpu --index-url https://download.pytorch.org/whl/cpu || goto :failed

echo.
echo [4/6] Photo repair libraries (GFPGAN and what it needs)...
rem basicsr is built from source and its setup.py imports torch. Building it inside this environment (no build
rem isolation), which already has torch, stops pip downloading a second copy of PyTorch just to build it
"%RPY%" %PIP% setuptools==78.1.0 || goto :failed
"%RPY%" %PIP% --no-build-isolation basicsr==1.4.2 -c tools\requirements-restore.txt || goto :failed
"%RPY%" %PIP% -r tools\requirements-restore.txt || goto :failed
".venv\Scripts\python.exe" tools\setup_helper.py patch || goto :failed

echo.
echo [5/6] Model files (recognition and photo repair)...
".venv\Scripts\python.exe" tools\setup_helper.py download || goto :failed

echo.
echo [6/6] Checking...
"%RPY%" -W ignore -c "import torch, basicsr, facexlib, gfpgan; print('  photo repair libraries load')" || goto :failed
".venv\Scripts\python.exe" app.py check || goto :failed

echo.
echo Setup finished. Double click "Memory Aid.bat" to start.
if /i not "%~1"=="--no-pause" pause
exit /b 0

:failed
echo.
echo Setup stopped because of the problem above. Fix it and run setup.bat again: finished steps are skipped.
if /i not "%~1"=="--no-pause" pause
exit /b 1
