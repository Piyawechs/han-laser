@echo off
REM Build HanLaser with Nuitka (standalone = onedir) on the Windows build PC.
REM Output: dist\HanLaser\HanLaser.exe  -> copy the WHOLE dist\HanLaser folder to the station PC.
REM Python 3.12 recommended: Nuitka can auto-download MinGW64 for it.
REM (Python 3.13+ needs Visual Studio 2022 Build Tools "Desktop development with C++".)
setlocal
cd /d "%~dp0"

set PY=
py -3.12 --version >nul 2>nul && set PY=py -3.12
if not defined PY ( where py >nul 2>nul && set PY=py -3 )
if not defined PY set PY=python
echo Using: %PY%
%PY% --version || goto :fail

if not exist .venv (
    %PY% -m venv .venv || goto :fail
)
call .venv\Scripts\activate.bat || goto :fail
python -m pip install --upgrade pip >nul
python -m pip install -r requirements-dev.txt || goto :fail

echo.
echo === Running tests ===
python -m pytest -q tests || goto :fail

echo.
echo === Building with Nuitka (standalone) ===
if exist build\main.dist rmdir /s /q build\main.dist
set "CAMERA="
python -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('cv2') is None)" && set "CAMERA=%CAMERA% --include-package=cv2"
python -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('pygrabber') is None)" && set "CAMERA=%CAMERA% --include-package=pygrabber"
python -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('zxingcpp') is None)" && set "CAMERA=%CAMERA% --include-module=zxingcpp"
python -m nuitka main.py ^
  --standalone ^
  --enable-plugin=pyside6 ^
  --include-package=ui ^
  --include-package=vendor ^
  %CAMERA% ^
  --include-data-dir=images=images ^
  --include-data-files=config.example.json=config.example.json ^
  --include-data-files=.env.example=.env.example ^
  --windows-console-mode=disable ^
  --windows-icon-from-ico=assets\han-laser.ico ^
  --output-dir=build ^
  --output-filename=HanLaser.exe ^
  --company-name="HanLaser" ^
  --product-name="HanLaser" ^
  --file-description="HanLaser marking and verification" ^
  --file-version=1.0.0.0 ^
  --product-version=1.0.0.0 ^
  --assume-yes-for-downloads ^
  --remove-output || goto :fail

if exist dist\HanLaser rmdir /s /q dist\HanLaser
if not exist dist mkdir dist
move build\main.dist dist\HanLaser >nul || goto :fail
copy /y config.example.json dist\HanLaser\config.example.json >nul || goto :fail
copy /y .env.example dist\HanLaser\.env.example >nul || goto :fail

echo.
echo === Smoke test: HanLaser.exe --diag ===
powershell -NoProfile -ExecutionPolicy Bypass -Command "$o = Join-Path $env:TEMP 'hanlaser-diag.txt'; $p = Start-Process 'dist\HanLaser\HanLaser.exe' -ArgumentList '--diag' -RedirectStandardOutput $o -Wait -PassThru; Get-Content $o; if ($p.ExitCode -ne 0 -or -not (Select-String -Path $o -Pattern '^diag ok$' -Quiet)) { exit 1 }" || goto :fail

echo.
echo === Zipping ===
if exist dist\HanLaser-1.0.0-windows.zip del /q dist\HanLaser-1.0.0-windows.zip
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'dist\HanLaser' -DestinationPath 'dist\HanLaser-1.0.0-windows.zip' -Force" || goto :fail

echo.
echo Done: dist\HanLaser\HanLaser.exe
echo Zip : dist\HanLaser-1.0.0-windows.zip  (no .env inside, this zip contains the FITS client code: do not publish it)
echo Copy the whole dist\HanLaser folder (or the zip) to the station PC (no Python needed there),
echo then create .env next to HanLaser.exe.
if /i not "%CI%"=="true" pause
exit /b 0

:fail
echo.
echo BUILD FAILED
if /i not "%CI%"=="true" pause
exit /b 1
