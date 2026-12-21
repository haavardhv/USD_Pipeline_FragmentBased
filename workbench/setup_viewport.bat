@echo off
setlocal
rem The workbench with a 3D viewport. Optional, and replaces setup.bat.
rem 1. Downloads micromamba, a single-file conda package manager, from its GitHub releases.
rem 2. Creates %LOCALAPPDATA%\EntityComposer\viewenv from conda-forge: Python 3.12, OpenUSD with
rem    imaging and usdview, PySide6, PyOpenGL, and ffmpeg for the render queue's movies;
rem    then opencolorio and OpenEXR from PyPI, for the render queue's Karma movies.
rem    A few hundred MB to download, about 1.5 GB on disk.
rem    No admin rights and no installed Python needed.
rem 3. Points the right-click entries at that environment. setup.bat points them back at the pip one.
rem Running it again updates the environment. uninstall.bat removes everything.

set "HERE=%~dp0"
set "ROOT=%LOCALAPPDATA%\EntityComposer"
set "MM=%ROOT%\micromamba.exe"
set "ENV=%ROOT%\viewenv"
set "MMVER=2.9.0-0"
set "PKGS=python=3.12 openusd=26.08 pyside6 pyopengl numpy ffmpeg"
if not exist "%ROOT%" mkdir "%ROOT%"

if not exist "%MM%" (
    echo Downloading micromamba %MMVER%
    curl -L --fail -o "%MM%" "https://github.com/mamba-org/micromamba-releases/releases/download/%MMVER%/micromamba-win-64" || goto fail
)

if exist "%ENV%\conda-meta" (
    echo Updating %ENV%
    "%MM%" install -y -r "%ROOT%\mamba" -p "%ENV%" -c conda-forge --override-channels %PKGS% || goto fail
) else (
    echo Creating %ENV%. This takes a few minutes.
    "%MM%" create -y -r "%ROOT%\mamba" -p "%ENV%" -c conda-forge --override-channels %PKGS% || goto fail
)

echo Adding fast-simplification, for Create proxy
"%ENV%\python.exe" -m pip install --no-deps --upgrade fast-simplification || goto fail

echo Adding OpenColorIO and OpenEXR, for the render queue's Karma movies
"%ENV%\python.exe" -m pip install --no-deps --upgrade opencolorio OpenEXR || goto fail

echo Checking the viewport
"%ENV%\python.exe" "%HERE%conda_env.py" --check || goto fail

echo Adding the Explorer right-click entries
call "%HERE%register.bat" "%ENV%\pythonw.exe" || goto fail

echo.
echo Done. Right-click any .usda, .usdc or .usd file and choose "Open in workbench":
echo the Viewport tab now works.
pause
exit /b 0

:fail
echo.
echo Setup stopped: see the message above.
echo If the download failed, conda-forge (conda.anaconda.org) or github.com may be blocked on this network.
pause
exit /b 1
