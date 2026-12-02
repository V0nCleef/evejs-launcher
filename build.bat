@echo off
setlocal
cd /d "%~dp0"
if not defined EVEJS_BUILD_PYTHON set "EVEJS_BUILD_PYTHON=python"
"%EVEJS_BUILD_PYTHON%" -m pip install -r requirements-build.txt --quiet
if errorlevel 1 exit /b 1
"%EVEJS_BUILD_PYTHON%" tools/build_managed.py --platform windows %*
exit /b %errorlevel%
