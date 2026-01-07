@echo off
echo ========================================
echo Starting Metadata Repository Server
echo ========================================
echo.

REM Check if virtual environment exists
if not exist venv (
    echo [ERROR] Virtual environment not found!
    echo Please run setup.bat first.
    pause
    exit /b 1
)

echo Activating virtual environment...
call venv\Scripts\activate.bat

echo.
echo Starting Flask server (local version)...
echo Server will run at: http://localhost:5000
echo Press Ctrl+C to stop the server
echo.
echo ========================================
echo.

REM Run the local version without Celery/Redis
python app_local.py

pause
