@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "VENV_PY=%CD%\.venv\Scripts\python.exe"
set "WINGET_PY=%LocalAppData%\Programs\Python\Python313\python.exe"

if exist "%VENV_PY%" (
    "%VENV_PY%" -c "import sys; assert sys.version_info >= (3, 12)" >nul 2>nul
    if not errorlevel 1 goto dependencies
)

call :find_python
if not errorlevel 1 goto venv

where winget.exe >nul 2>nul
if errorlevel 1 (
    echo WinGet is required to install Python automatically. Install App Installer or Python 3.12+ from python.org.
    goto failed
)
echo Installing Python 3.13 for the current user...
winget install --id Python.Python.3.13 --exact --source winget --scope user --accept-package-agreements --accept-source-agreements --disable-interactivity
if errorlevel 1 goto failed
call :find_python
if errorlevel 1 goto failed

:venv
echo Preparing virtual environment...
"%SYSTEM_PY%" %PY_ARGS% -m venv .venv
if errorlevel 1 goto failed

:dependencies
"%VENV_PY%" -m pip --version >nul 2>nul
if errorlevel 1 (
    "%VENV_PY%" -m ensurepip --upgrade
    if errorlevel 1 goto failed
)
"%VENV_PY%" -m pip --disable-pip-version-check install -r requirements.txt
if errorlevel 1 goto failed
"%VENV_PY%" -m pip --disable-pip-version-check check
if errorlevel 1 goto failed

"%VENV_PY%" run.py %*
if errorlevel 1 goto failed
exit /b 0

:find_python
set "SYSTEM_PY=%WINGET_PY%"
set "PY_ARGS="
if exist "%SYSTEM_PY%" (
    "%SYSTEM_PY%" -c "import sys; assert sys.version_info >= (3, 12)" >nul 2>nul
    if not errorlevel 1 exit /b 0
)
set "SYSTEM_PY=py.exe"
set "PY_ARGS=-3"
"%SYSTEM_PY%" %PY_ARGS% -c "import sys; assert sys.version_info >= (3, 12)" >nul 2>nul
if not errorlevel 1 exit /b 0
set "PY_ARGS="
for /f "delims=" %%P in ('where python.exe 2^>nul ^| findstr /v /i "WindowsApps"') do (
    "%%P" -c "import sys; assert sys.version_info >= (3, 12)" >nul 2>nul
    if not errorlevel 1 (
        set "SYSTEM_PY=%%P"
        exit /b 0
    )
)
exit /b 1

:failed
echo Startup failed. See the command output above.
if /i not "%~1"=="--no-browser" pause
exit /b 1
