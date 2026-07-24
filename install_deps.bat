@echo off
setlocal enabledelayedexpansion

echo ============================================
echo  CONFIGURANDO AMBIENTE DO PROJETO
echo ============================================
echo.

REM Detecta o diretorio atual do script
set "PROJECT_DIR=%~dp0"
set "VENV_DIR=%PROJECT_DIR%.venv"

echo Diretorio do projeto: %PROJECT_DIR%
echo Diretorio do venv:    %VENV_DIR%
echo.

REM -----------------------------------------------
REM PASSO 1: Verifica se Python esta instalado
REM -----------------------------------------------
echo [1/5] Verificando Python...
python --version >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERRO] Python nao encontrado no PATH!
    echo Instale o Python 3.10+ em: https://www.python.org/downloads/
    echo Marque a opcao "Add Python to PATH" durante a instalacao.
    pause
    exit /b 1
)
python --version
echo [OK] Python encontrado.
echo.

REM -----------------------------------------------
REM PASSO 2: Remove o venv antigo/corrompido
REM -----------------------------------------------
echo [2/5] Removendo venv antigo (se existir)...
if exist "%VENV_DIR%" (
    rmdir /s /q "%VENV_DIR%"
    echo [OK] Venv antigo removido.
) else (
    echo [OK] Nenhum venv antigo encontrado.
)
echo.

REM -----------------------------------------------
REM PASSO 3: Cria novo venv no diretorio correto
REM -----------------------------------------------
echo [3/5] Criando novo ambiente virtual...
python -m venv "%VENV_DIR%"
if %ERRORLEVEL% NEQ 0 (
    echo [ERRO] Falha ao criar o venv!
    pause
    exit /b 1
)
echo [OK] Venv criado em: %VENV_DIR%
echo.

REM -----------------------------------------------
REM PASSO 4: Atualiza pip e instala dependencias
REM -----------------------------------------------
echo [4/5] Instalando dependencias...
"%VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip
if %ERRORLEVEL% NEQ 0 (
    echo [AVISO] Falha ao atualizar pip, continuando...
)

"%VENV_DIR%\Scripts\pip.exe" install -r "%PROJECT_DIR%requirements.txt" --upgrade
if %ERRORLEVEL% NEQ 0 (
    echo [ERRO] Falha ao instalar dependencias!
    pause
    exit /b 1
)
echo [OK] Dependencias instaladas.
echo.

REM -----------------------------------------------
REM PASSO 5: Verifica instalacoes criticas
REM -----------------------------------------------
echo [5/5] Verificando modulos criticos...

"%VENV_DIR%\Scripts\python.exe" -c "import requests; print('[OK] requests', requests.__version__)"
"%VENV_DIR%\Scripts\python.exe" -c "import keyboard; print('[OK] keyboard OK')"
"%VENV_DIR%\Scripts\python.exe" -c "import PIL; print('[OK] Pillow', PIL.__version__)"
"%VENV_DIR%\Scripts\python.exe" -c "import psutil; print('[OK] psutil', psutil.__version__)"
"%VENV_DIR%\Scripts\python.exe" -c "import websockets; print('[OK] websockets', websockets.__version__)"
"%VENV_DIR%\Scripts\python.exe" -c "import Cryptodome; print('[OK] pycryptodomex OK')"
"%VENV_DIR%\Scripts\python.exe" -c "import mss; print('[OK] mss OK')"
"%VENV_DIR%\Scripts\python.exe" -c "import PyInstaller; print('[OK] PyInstaller', PyInstaller.__version__)"

echo.
echo ============================================
echo  AMBIENTE CONFIGURADO COM SUCESSO!
echo.
echo  Proximos passos:
echo    1. Execute build_now.py para compilar
echo    2. Ou use o dashboard (builder.py)
echo ============================================
pause
