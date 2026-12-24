@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHON="
.venv\Scripts\python.exe -c "import pip" >nul 2>nul && set "PYTHON=.venv\Scripts\python.exe"
rem Thu tung ban Python, vi "py -3" co the tro toi mot ban da bi go.
for %%P in ("py -3.12" "py -3.13" "py -3" "python") do (
  if not defined PYTHON %%~P -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>nul && set "PYTHON=%%~P"
)
if defined PYTHON (
  %PYTHON% scripts\start.py %*
) else (
  echo Chưa tìm thấy Python 3.12 trở lên. Cài từ https://www.python.org/downloads rồi chạy lại.
)
pause
