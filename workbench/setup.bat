@echo off
setlocal
rem Entity composer, one-time setup.
rem 1. Creates a private Python environment in %LOCALAPPDATA%\EntityComposer\venv with PySide6 and
rem    OpenUSD (usd-core from pip: everything but the 3D viewport).
rem 2. Adds the Explorer right-click entries, for your user only (register.bat lists them).
rem For the 3D viewport in the workbench, run setup_viewport.bat instead (or afterwards).
rem Running setup.bat again points the entries back at this environment.
rem Run uninstall.bat to remove everything.

set "HERE=%~dp0"
set "ENV=%LOCALAPPDATA%\EntityComposer\venv"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo Python 3 was not found. Install it from python.org, then run setup.bat again.
    echo Or run setup_viewport.bat, which brings its own Python.
    pause
    exit /b 1
)

echo Creating the Python environment in %ENV%
%PY% -m venv "%ENV%" || goto fail
"%ENV%\Scripts\python.exe" -m pip install --upgrade pip
"%ENV%\Scripts\python.exe" -m pip install PySide6-Essentials usd-core fast-simplification || goto fail

echo Adding the Explorer right-click entries
call "%HERE%register.bat" "%ENV%\Scripts\pythonw.exe" || goto fail

echo.
echo Done. Right-click any USD file and choose "Open in workbench",
echo right-click inside assets\, sets\ or shots\ and choose "New entity here",
echo or right-click a fragment folder and choose "Assemble fragment".
echo On Windows 11 the entries are under "Show more options".
pause
exit /b 0

:fail
echo.
echo Setup stopped: see the message above.
pause
exit /b 1
