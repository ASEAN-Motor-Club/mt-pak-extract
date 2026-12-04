@echo off
setlocal
set "BLENDER=C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
set "FMODEL_DIR=C:\Users\freeman\Downloads\FModel\Output\Exports"
set "OUT_DIR=%~dp0"
if "%OUT_DIR:~-1%"=="\" set "OUT_DIR=%OUT_DIR:~0,-1%"

echo Building AMC_BuildingDesigner.blend and AMC_PropLibrary.blend...
echo   Blender:    %BLENDER%
echo   FModel dir: %FMODEL_DIR%
echo   Output dir: %OUT_DIR%
echo.

"%BLENDER%" --background --python "%OUT_DIR%\import_fmodel_library.py" -- --fmodel-dir "%FMODEL_DIR%" --out-dir "%OUT_DIR%"
echo.
echo Done! Open %OUT_DIR%\AMC_BuildingDesigner.blend in Blender.
pause
