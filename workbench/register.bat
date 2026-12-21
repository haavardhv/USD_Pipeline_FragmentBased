@echo off
rem Adds the Explorer right-click entries, for your user only (HKEY_CURRENT_USER).
rem setup.bat and setup_viewport.bat call this with the pythonw.exe the tools should run with.
rem Every entry opens the workbench; if it's already open, the file goes to that window.
rem   on a .usda, .usdc or .usd file:  Open in workbench
rem   on an .exr file:                 Where used (workbench)
rem   on a folder, or inside one:      New entity here, Assemble fragment
rem   a project file (.mzproject):     double-click opens the project
setlocal
set "HERE=%~dp0"
set "PYW=%~1"
if not exist "%PYW%" (
    echo register.bat: "%PYW%" does not exist.
    exit /b 1
)
set "RUN=\"%PYW%\" \"%HERE%entity_composer.py\""
set "K=HKCU\Software\Classes"
rem entries from earlier versions
reg delete "%K%\SystemFileAssociations\.usda\shell\EntityComposer" /f >nul 2>nul
reg delete "%K%\SystemFileAssociations\.usda\shell\EntityInspect" /f >nul 2>nul
reg delete "%K%\SystemFileAssociations\.usdc\shell\EntityInspect" /f >nul 2>nul
reg delete "%K%\SystemFileAssociations\.usd\shell\EntityInspect" /f >nul 2>nul
reg delete "%K%\SystemFileAssociations\.exr\shell\EntityInspect" /f >nul 2>nul

reg add "%K%\SystemFileAssociations\.usda\shell\EntityWorkbench" /ve /d "Open in workbench" /f >nul || exit /b 1
reg add "%K%\SystemFileAssociations\.usda\shell\EntityWorkbench\command" /ve /d "%RUN% \"%%1\"" /f >nul || exit /b 1
reg add "%K%\SystemFileAssociations\.usdc\shell\EntityWorkbench" /ve /d "Open in workbench" /f >nul || exit /b 1
reg add "%K%\SystemFileAssociations\.usdc\shell\EntityWorkbench\command" /ve /d "%RUN% \"%%1\"" /f >nul || exit /b 1
reg add "%K%\SystemFileAssociations\.usd\shell\EntityWorkbench" /ve /d "Open in workbench" /f >nul || exit /b 1
reg add "%K%\SystemFileAssociations\.usd\shell\EntityWorkbench\command" /ve /d "%RUN% \"%%1\"" /f >nul || exit /b 1
reg add "%K%\SystemFileAssociations\.exr\shell\EntityWorkbench" /ve /d "Where used (workbench)" /f >nul || exit /b 1
reg add "%K%\SystemFileAssociations\.exr\shell\EntityWorkbench\command" /ve /d "%RUN% \"%%1\"" /f >nul || exit /b 1
reg add "%K%\Directory\Background\shell\EntityComposerNew" /ve /d "New entity here" /f >nul || exit /b 1
reg add "%K%\Directory\Background\shell\EntityComposerNew\command" /ve /d "%RUN% --new \"%%V\"" /f >nul || exit /b 1
reg add "%K%\Directory\shell\EntityComposerNew" /ve /d "New entity here" /f >nul || exit /b 1
reg add "%K%\Directory\shell\EntityComposerNew\command" /ve /d "%RUN% --new \"%%1\"" /f >nul || exit /b 1
reg add "%K%\Directory\shell\EntityComposerAssemble" /ve /d "Assemble fragment" /f >nul || exit /b 1
reg add "%K%\Directory\shell\EntityComposerAssemble\command" /ve /d "%RUN% --assemble \"%%1\"" /f >nul || exit /b 1
reg add "%K%\Directory\Background\shell\EntityComposerAssemble" /ve /d "Assemble fragment" /f >nul || exit /b 1
reg add "%K%\Directory\Background\shell\EntityComposerAssemble\command" /ve /d "%RUN% --assemble \"%%V\"" /f >nul || exit /b 1
rem the project file, as Unreal's .uproject: its own file type, opened by a double-click
reg add "%K%\.mzproject" /ve /d "Myreze.WorkbenchProject" /f >nul || exit /b 1
reg add "%K%\Myreze.WorkbenchProject" /ve /d "Workbench project" /f >nul || exit /b 1
reg add "%K%\Myreze.WorkbenchProject\DefaultIcon" /ve /d "%HERE%icons\app\workbench.ico" /f >nul || exit /b 1
reg add "%K%\Myreze.WorkbenchProject\shell\open" /ve /d "Open in workbench" /f >nul || exit /b 1
reg add "%K%\Myreze.WorkbenchProject\shell\open\command" /ve /d "%RUN% \"%%1\"" /f >nul || exit /b 1
echo The right-click entries now run "%PYW%".
exit /b 0
