@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

echo ===============================================================================
echo               AuditPDF — CGM-Rio ^| Instalador e Inicializador
echo ===============================================================================
echo.

set "ARG1=%~1"

:: -----------------------------------------------------------------------------
:: Etapa 1 — Verificar Python
:: -----------------------------------------------------------------------------
echo [1/6] Verificando instalacao do Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao foi encontrado no sistema.
    echo Por favor, instale o Python 3.12+ (ex: winget install Python.Python.3.12)
    echo e certifique-se de marcar a opcao "Add Python to PATH".
    echo.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo [OK] %%v detectado.
echo.

:: -----------------------------------------------------------------------------
:: Etapa 2 — Verificar Tesseract OCR
:: -----------------------------------------------------------------------------
echo [2/6] Verificando Tesseract OCR...
set "TESSERACT_FOUND=0"

if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" (
    set "TESSERACT_FOUND=1"
) else if exist "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe" (
    set "TESSERACT_FOUND=1"
) else if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" (
    set "TESSERACT_FOUND=1"
) else (
    where tesseract >nul 2>&1
    if not errorlevel 1 set "TESSERACT_FOUND=1"
)

if "!TESSERACT_FOUND!"=="1" (
    echo [OK] Tesseract OCR detectado no sistema.
) else (
    echo [AVISO] Tesseract OCR nao foi encontrado nos caminhos padrao ou no PATH.
    echo Tentando instalar automaticamente via winget...
    where winget >nul 2>&1
    if not errorlevel 1 (
        winget install -e --id UB-Mannheim.TesseractOCR --accept-source-agreements --accept-package-agreements
        echo Lembre-se de garantir o arquivo por.traineddata na pasta tessdata do Tesseract.
    ) else (
        echo [AVISO] winget nao disponivel. Por favor, instale o Tesseract OCR 5 manualmente
        echo e garanta o pacote de idioma portugues (por.traineddata).
    )
)
echo.

:: -----------------------------------------------------------------------------
:: Etapa 3 — Criar e Ativar Ambiente Virtual (.venv)
:: -----------------------------------------------------------------------------
echo [3/6] Configurando ambiente virtual (.venv)...
if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual Python em .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERRO] Falha ao criar ambiente virtual .venv.
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 (
    echo [ERRO] Falha ao ativar ambiente virtual .venv.
    pause
    exit /b 1
)
echo [OK] Ambiente virtual ativado (.venv).
echo.

:: -----------------------------------------------------------------------------
:: Etapa 4 — Instalar Dependencias
:: -----------------------------------------------------------------------------
echo [4/6] Verificando dependencias Python...
set "NEED_INSTALL=0"
if not exist ".venv\.installed" set "NEED_INSTALL=1"
if /i "%ARG1%"=="--reinstall" set "NEED_INSTALL=1"

if "!NEED_INSTALL!"=="1" (
    echo Atualizando gerenciador de pacotes pip...
    python -m pip install --upgrade pip

    echo Instalando dependencias principais e de desenvolvimento...
    python -m pip install -e ".[dev]"
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar dependencias do projeto.
        pause
        exit /b 1
    )

    echo Verificando instalacao opcional de IA Local (llama-cpp-python)...
    python -m pip install -e ".[ai]"
    if errorlevel 1 (
        echo [AVISO] llama-cpp-python nao instalado; o AuditPDF funcionara normalmente no Modo Rapido (Tesseract).
    ) else (
        echo [OK] Dependencias de IA Local instaladas com sucesso.
    )

    echo ok > ".venv\.installed"
    echo [OK] Instalacao de dependencias concluida com sucesso.
) else (
    echo [OK] Dependencias ja instaladas. Para forcar reinstalacao, execute com --reinstall.
)
echo.

:: -----------------------------------------------------------------------------
:: Etapa 5 — Verificar Modelos VLM
:: -----------------------------------------------------------------------------
echo [5/6] Verificando modelos neurais VLM locais...
if exist "models\4B.gguf" (
    if exist "models\4B-mmproj.gguf" (
        echo [OK] Modelos VLM encontrados em models\ (Modo Hibrido com IA habilitado).
    ) else (
        echo [INFO] Modelos VLM (4B.gguf / 4B-mmproj.gguf) ausentes em models\ — operando em Modo Rapido (Tesseract).
    )
) else (
    echo [INFO] Modelos VLM (4B.gguf / 4B-mmproj.gguf) ausentes em models\ — operando em Modo Rapido (Tesseract).
)
echo.

:: -----------------------------------------------------------------------------
:: Etapa 6 — Execucao (Testes ou Aplicacao)
:: -----------------------------------------------------------------------------
echo [6/6] Execucao...
if /i "%ARG1%"=="--test" (
    echo Executando bateria de testes automatizados (Modo Rapido)...
    echo.
    python -m pytest -q -m "not slow"
    set "TEST_CODE=!ERRORLEVEL!"
    echo.
    pause
    exit /b !TEST_CODE!
) else (
    echo Iniciando AuditPDF...
    echo.
    python main.py
    if errorlevel 1 (
        echo.
        echo [ERRO] O AuditPDF encerrou com erro.
        pause
        exit /b 1
    )
)
