@echo off
REM ============================================================
REM EMERGENCY FIX - Run this if pip doesn't work
REM ============================================================

echo.
echo ============================================================
echo   PYTHON / PIP EMERGENCY FIX
echo ============================================================
echo.
echo This will fix Python and pip issues, then install dependencies
echo.
pause

cd /d "C:\Users\hockad\Downloads\GodFetBot"

echo.
echo Running fix script...
echo.

python FIX_PYTHON.py

pause
