@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === FramePilot AI - instalacao ===
where python >nul 2>nul || (echo Python 3.11+ nao encontrado no PATH. Instale em python.org e tente de novo. & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (
    echo Criando ambiente virtual .venv ...
    python -m venv .venv || (echo Falha ao criar o ambiente virtual. & pause & exit /b 1)
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt || (echo Falha ao instalar dependencias. & pause & exit /b 1)
echo.
echo Instalacao concluida. Execute run.bat para abrir o FramePilot AI.
echo (FFmpeg e opcional para abrir o app, mas necessario para duracao/miniaturas de video: winget install Gyan.FFmpeg)
pause
