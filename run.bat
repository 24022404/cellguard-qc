@echo off
REM Visual QC Agent - chay mot lenh tren Windows: bam dup run.bat hoac go "run.bat" trong cmd
setlocal
cd /d "%~dp0"
chcp 65001 >nul 2>&1
set "PYTHONUTF8=1"
set "QCPY="

REM 1) Uu tien Python Launcher "py" voi ban 3.12 / 3.11 / 3.10
where py >nul 2>&1
if not errorlevel 1 (
  py -3.12 -c "import sys" >nul 2>&1
  if not errorlevel 1 set "QCPY=py -3.12"
)
if not defined QCPY (
  where py >nul 2>&1
  if not errorlevel 1 (
    py -3.11 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "QCPY=py -3.11"
  )
)
if not defined QCPY (
  where py >nul 2>&1
  if not errorlevel 1 (
    py -3.10 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "QCPY=py -3.10"
  )
)

REM 2) Neu khong co, dung "python" trong PATH neu dung phien ban 3.10-3.12
if not defined QCPY (
  python -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,12) else 1)" >nul 2>&1
  if not errorlevel 1 set "QCPY=python"
)

if not defined QCPY (
  echo.
  echo [LOI] Khong tim thay Python 3.10, 3.11 hoac 3.12.
  echo   Tai Python 3.12: https://www.python.org/downloads/release/python-3128/
  echo   Chon "Windows installer 64-bit", tick "Add python.exe to PATH", cai xong chay lai run.bat
  echo.
  pause
  exit /b 1
)

echo Dung Python: %QCPY%
%QCPY% run.py %*
set "QCRC=%ERRORLEVEL%"
if not "%QCRC%"=="0" (
  echo.
  echo Chuong trinh dung voi ma loi %QCRC%. Xem thong bao phia tren.
  pause
)
endlocal & exit /b %QCRC%
