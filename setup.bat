@echo off
echo ========================================
echo Metadata Repository Setup for Windows
echo ========================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH
    echo Please install Python 3.8+ from python.org
    pause
    exit /b 1
)

echo [1/5] Python found. Creating virtual environment...
if exist venv (
    echo Virtual environment already exists. Skipping...
) else (
    python -m venv venv
    echo Virtual environment created.
)

echo.
echo [2/5] Activating virtual environment...
call venv\Scripts\activate.bat

echo.
echo [3/5] Upgrading pip...
python -m pip install --upgrade pip

echo.
echo [4/5] Installing required packages...
pip install -r requirements.txt

echo.
echo [5/5] Creating instance directory for database...
if not exist instance (
    mkdir instance
    echo Instance directory created.
) else (
    echo Instance directory already exists.
)

echo.
echo ========================================
echo Setup completed successfully!
echo ========================================
echo.
echo To run the application:
echo   1. Run 'start_server.bat'
echo   2. Open http://localhost:5000 in your browser
echo.
echo Note: The application will use the sample data in data/synthea/
echo You can add your own CSV files to that directory.
echo.
pause
