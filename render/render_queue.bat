@echo off
rem Render queue: renders shots with husk on this machine.
rem Runs in the workbench's Python environment, so run workbench\setup.bat (or setup_viewport.bat) once first.
rem Drag a shot file or the project folder onto this file to open on it.
setlocal
set "HERE=%~dp0"
set "PYW=%LOCALAPPDATA%\EntityComposer\viewenv\pythonw.exe"
if not exist "%PYW%" set "PYW=%LOCALAPPDATA%\EntityComposer\venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
    echo The workbench's Python environment was not found.
    echo Run workbench\setup.bat once, then try again.
    pause
    exit /b 1
)
start "" "%PYW%" "%HERE%render_queue.py" %*
