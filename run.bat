@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo Ambiente nao encontrado. Executando install.bat primeiro...
    call install.bat
)
call .venv\Scripts\activate.bat
python main.py
if errorlevel 1 pause
