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
where ffprobe >nul 2>nul || winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
echo.
echo Instalacao concluida. Agora abra o Claude nesta pasta (digite: claude).
pause
