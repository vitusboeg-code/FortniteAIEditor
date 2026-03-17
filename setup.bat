@echo off
echo ============================================
echo   FortniteAI Editor — Setup
echo ============================================
echo.

echo [1/4] Checking Python...
python --version
if %errorlevel% neq 0 (
    echo ERROR: Python 3.10+ is required. Install from https://python.org
    pause
    exit /b 1
)

echo.
echo [2/4] Checking Node.js...
node --version
if %errorlevel% neq 0 (
    echo ERROR: Node.js 18+ is required. Install from https://nodejs.org
    pause
    exit /b 1
)

echo.
echo [3/4] Installing Python dependencies...
cd backend
pip install -r requirements.txt
cd ..

echo.
echo [4/4] Installing frontend dependencies...
cd frontend
npm install
cd ..

echo.
echo ============================================
echo   Setup complete!
echo.
echo   To run the app:
echo     1. Open terminal 1: cd backend ^& python run.py
echo     2. Open terminal 2: cd frontend ^& npm start
echo     3. Open http://localhost:3000
echo ============================================
pause
