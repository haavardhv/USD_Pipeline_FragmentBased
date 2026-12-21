@echo off
rem Removes the Explorer right-click entries and everything setup.bat and setup_viewport.bat made
rem (%LOCALAPPDATA%\EntityComposer: the pip environment, the conda environment and micromamba).
set "K=HKCU\Software\Classes"
reg delete "%K%\SystemFileAssociations\.usda\shell\EntityComposer" /f >nul 2>nul
reg delete "%K%\SystemFileAssociations\.usda\shell\EntityInspect" /f >nul 2>nul
reg delete "%K%\SystemFileAssociations\.usdc\shell\EntityInspect" /f >nul 2>nul
reg delete "%K%\SystemFileAssociations\.usd\shell\EntityInspect" /f >nul 2>nul
reg delete "%K%\SystemFileAssociations\.exr\shell\EntityInspect" /f >nul 2>nul
for %%E in (.usda .usdc .usd .exr) do reg delete "%K%\SystemFileAssociations\%%E\shell\EntityWorkbench" /f >nul 2>nul
reg delete "%K%\Directory\Background\shell\EntityComposerNew" /f >nul 2>nul
reg delete "%K%\Directory\shell\EntityComposerNew" /f >nul 2>nul
reg delete "%K%\Directory\shell\EntityComposerAssemble" /f >nul 2>nul
reg delete "%K%\Directory\Background\shell\EntityComposerAssemble" /f >nul 2>nul
reg delete "%K%\.mzproject" /f >nul 2>nul
reg delete "%K%\Myreze.WorkbenchProject" /f >nul 2>nul
if exist "%LOCALAPPDATA%\EntityComposer" rmdir /s /q "%LOCALAPPDATA%\EntityComposer"
echo Entity composer removed.
pause
