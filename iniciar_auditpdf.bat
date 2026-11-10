@echo off
setlocal
cd /d "%~dp0"

echo ===============================================================================
echo                AuditPDF - CGM-Rio : Instalador e Inicializador
echo ===============================================================================
echo.

set "ARG1=%~1"
set "SYS_PY="

:: -----------------------------------------------------------------------------
:: Etapa 1 - Localizar Python 3.12+
:: -----------------------------------------------------------------------------
echo [1/6] Verificando instalacao do Python...
python --version >nul 2>&1
if not errorlevel 1 set "SYS_PY=python"
if defined SYS_PY goto PYTHON_OK

py -3 --version >nul 2>&1
if not errorlevel 1 set "SYS_PY=py -3"
if defined SYS_PY goto PYTHON_OK

echo [ERRO] Python nao foi encontrado no sistema.
echo Instale o Python 3.12+ pelo comando: winget install Python.Python.3.12
echo e marque a opcao Add Python to PATH.
echo.
pause
exit /b 1

:PYTHON_OK
%SYS_PY% --version
echo.

:: -----------------------------------------------------------------------------
:: Etapa 2 - Verificar Tesseract OCR
:: -----------------------------------------------------------------------------
echo [2/6] Verificando Tesseract OCR...
if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" goto TESS_OK
if exist "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe" goto TESS_OK
if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" goto TESS_OK
where tesseract >nul 2>&1
if not errorlevel 1 goto TESS_OK

echo [AVISO] Tesseract OCR nao encontrado nos caminhos padrao.
where winget >nul 2>&1
if errorlevel 1 goto TESS_MANUAL
echo Tentando instalar Tesseract OCR via winget...
winget install -e --id UB-Mannheim.TesseractOCR --accept-source-agreements --accept-package-agreements
echo [IMPORTANTE] Certifique-se de que o arquivo por.traineddata esteja na pasta tessdata.
goto TESS_DONE

:TESS_MANUAL
echo [AVISO] Instale o Tesseract OCR 5 manualmente com o pacote de idioma Portugues - por.traineddata.
goto TESS_DONE

:TESS_OK
echo [OK] Tesseract OCR detectado no sistema.

:TESS_DONE
echo.

:: -----------------------------------------------------------------------------
:: Etapa 3 - Verificar ou Criar Ambiente Virtual .venv
:: -----------------------------------------------------------------------------
echo [3/6] Verificando ambiente virtual .venv...
set "VENV_PY=.venv\Scripts\python.exe"
if exist "%VENV_PY%" goto VENV_OK

echo Criando ambiente virtual em .venv...
%SYS_PY% -m venv .venv
if errorlevel 1 goto VENV_ERR

:VENV_OK
echo [OK] Ambiente virtual pronto em .venv.
echo.
goto STEP_DEPS

:VENV_ERR
echo [ERRO] Falha ao criar o ambiente virtual .venv.
pause
exit /b 1

:: -----------------------------------------------------------------------------
:: Etapa 4 - Instalar Dependencias
:: -----------------------------------------------------------------------------
:STEP_DEPS
echo [4/6] Verificando dependencias Python...
if /i "%ARG1%"=="--reinstall" goto DO_INSTALL
if not exist ".venv\.installed" goto DO_INSTALL
"%VENV_PY%" -c "import PySide6, fitz, cv2, pytesseract, openpyxl, pydantic, psutil, docx, llama_cpp" >nul 2>&1
if errorlevel 1 goto DO_INSTALL

echo [OK] Dependencias ja instaladas. Use --reinstall se quiser atualizar.
goto DEPS_DONE

:DO_INSTALL
echo Atualizando pip...
"%VENV_PY%" -m pip install --upgrade pip

echo Instalando dependencias principais do AuditPDF...
"%VENV_PY%" -m pip install -e ".[dev]"
if errorlevel 1 goto DEPS_ERR

echo Instalando motor de IA Local pre-compilado - llama-cpp-python...
if exist "resources\wheels\llama_cpp_python-0.3.36-py3-none-win_amd64.whl" goto INSTALL_LOCAL_WHL
"%VENV_PY%" -m pip install llama-cpp-python --prefer-binary --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
goto CHECK_LLAMA

:INSTALL_LOCAL_WHL
"%VENV_PY%" -m pip install "resources\wheels\llama_cpp_python-0.3.36-py3-none-win_amd64.whl"

:CHECK_LLAMA
"%VENV_PY%" -c "import llama_cpp" >nul 2>&1
if errorlevel 1 echo [AVISO] llama-cpp-python nao instalado. O AuditPDF operara no Modo Rapido Tesseract.
if not errorlevel 1 echo [OK] llama-cpp-python instalado com sucesso sem necessidade de CMake.

echo ok > ".venv\.installed"
echo [OK] Dependencias instaladas com sucesso.
goto DEPS_DONE

:DEPS_ERR
echo [ERRO] Falha ao instalar as dependencias principais do projeto.
pause
exit /b 1

:DEPS_DONE
echo.

:: -----------------------------------------------------------------------------
:: Etapa 5 - Verificar Modelos VLM Locais
:: -----------------------------------------------------------------------------
echo [5/6] Verificando modelos neurais VLM em models\...
if exist "models\NuExtract3-Q5_K_M.gguf" (
    echo [OK] Modelo neural NuExtract3-Q5_K_M.gguf encontrado - Modo Hibrido IA habilitado.
    goto VLM_DONE
)
if exist "models\4B.gguf" (
    echo [OK] Modelo neural 4B.gguf encontrado - Modo Hibrido IA habilitado.
    goto VLM_DONE
)
echo [INFO] Modelos VLM ausentes em models\ - operando em Modo Rapido Tesseract.
goto VLM_DONE

:VLM_DONE
echo.

:: -----------------------------------------------------------------------------
:: Etapa 6 - Executar Testes ou Iniciar Aplicacao
:: -----------------------------------------------------------------------------
echo [6/6] Iniciando...
if /i "%ARG1%"=="--test" goto RUN_TESTS
if /i "%ARG1%"=="--check" goto RUN_CHECK

echo Abrindo AuditPDF...
"%VENV_PY%" main.py
if errorlevel 1 goto APP_ERR
exit /b 0

:RUN_TESTS
echo Executando bateria de testes automatizados...
echo.
"%VENV_PY%" -m pytest -q -m "not slow"
set "EXIT_CODE=%ERRORLEVEL%"
echo.
pause
exit /b %EXIT_CODE%

:RUN_CHECK
echo [OK] Verificacao de ambiente concluida com sucesso.
exit /b 0

:APP_ERR
echo.
echo [ERRO] O AuditPDF encerrou com falha. Verifique os logs acima.
pause
exit /b 1
