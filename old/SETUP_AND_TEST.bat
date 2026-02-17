@echo off
REM ============================================================
REM POLYMARKET BOT - ONE-CLICK SETUP
REM ============================================================

echo.
echo ============================================================
echo   POLYMARKET BOT - AUTOMATIC SETUP
echo ============================================================
echo.
echo This will:
echo   1. Install dependencies
echo   2. Test API keys  
echo   3. Run simulation
echo.
echo Press any key to start or Ctrl+C to cancel...
pause >nul

REM Change to bot directory
cd /d "C:\Users\hockad\Downloads\GodFetBot"

REM Check if we're in the right place
if not exist "polymarket_super_bot.py" (
    echo.
    echo ERROR: Cannot find bot files!
    echo Make sure you're in the correct directory.
    echo Current directory: %CD%
    echo.
    pause
    exit /b 1
)

echo.
echo Found bot files in: %CD%
echo.

REM Run the Python setup script
python SETUP_AND_TEST.py

REM Keep window open
echo.
pause
