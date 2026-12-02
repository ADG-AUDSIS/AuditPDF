@echo off
:: SPDX-License-Identifier: AGPL-3.0-or-later
:: Copyright (C) 2026 AUDSIS-ADG-SUBAC-Controladoria Geral do Municipio | Prefeitura da Cidade do Rio de Janeiro
::
:: This program is free software: you can redistribute it and/or modify
:: it under the terms of the GNU Affero General Public License as published by
:: the Free Software Foundation, either version 3 of the License, or
:: (at your option) any later version.
::
:: This program is distributed in the hope that it will be useful,
:: but WITHOUT ANY WARRANTY; without even the implied warranty of
:: MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
:: GNU Affero General Public License for more details.
::
:: You should have received a copy of the GNU Affero General Public License
:: along with this program.  If not, see <https://www.gnu.org/licenses/>.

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
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
if not errorlevel 1 set "SYS_PY=python"
if defined SYS_PY goto PYTHON_OK

py -3.12 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
if not errorlevel 1 set "SYS_PY=py -3.12"
if defined SYS_PY goto PYTHON_OK

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
if not errorlevel 1 set "SYS_PY=py -3"
if defined SYS_PY goto PYTHON_OK

echo [ERRO] Python 3.12+ nao foi encontrado no sistema.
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
set "LLAMA_MODE=auto"
if /i "%ARG1%"=="--cpu" set "LLAMA_MODE=cpu"
if /i "%ARG1%"=="--gpu" set "LLAMA_MODE=vulkan"
if /i "%ARG1%"=="--vulkan" set "LLAMA_MODE=vulkan"
if /i "%ARG1%"=="--cuda" set "LLAMA_MODE=cuda"

set "IS_MAINT_FLAG=0"
if /i "%ARG1%"=="--reinstall" set "IS_MAINT_FLAG=1"
if /i "%ARG1%"=="--cpu" set "IS_MAINT_FLAG=1"
if /i "%ARG1%"=="--gpu" set "IS_MAINT_FLAG=1"
if /i "%ARG1%"=="--vulkan" set "IS_MAINT_FLAG=1"
if /i "%ARG1%"=="--cuda" set "IS_MAINT_FLAG=1"

:: Descobre dinamicamente qualquer wheel local llama_cpp_python em resources\wheels\
:: (executado antes dos desvios --reinstall/--gpu/--vulkan/--cuda para uso offline)
set "LOCAL_LLAMA_WHL="
for %%F in ("resources\wheels\llama_cpp_python-*.whl") do set "LOCAL_LLAMA_WHL=%%~fF"

set "PIP_TARGET=."
if /i "%ARG1%"=="--dev" (
    set "PIP_TARGET=.[dev]"
    set "IS_MAINT_FLAG=1"
)
if /i "%ARG1%"=="--dev" goto DO_INSTALL
if /i "%ARG1%"=="--reinstall" goto DO_INSTALL
if not exist ".venv\.installed" goto DO_INSTALL
if /i "%ARG1%"=="--cpu" goto INSTALL_LLAMA_ONLY
if /i "%ARG1%"=="--gpu" goto INSTALL_LLAMA_ONLY
if /i "%ARG1%"=="--vulkan" goto INSTALL_LLAMA_ONLY
if /i "%ARG1%"=="--cuda" goto INSTALL_LLAMA_ONLY
"%VENV_PY%" -c "import PySide6, fitz, cv2, pytesseract, openpyxl, pydantic, psutil, keyring, PIL, jinja2, diskcache" >nul 2>&1
if errorlevel 1 goto DO_INSTALL

:: Se o ambiente foi instalado antes com wheel CPU-only (sem escolha explicita --cpu) e ha Vulkan, migra 1x
if exist ".venv\.llama_mode_cpu" goto DEPS_ALREADY_OK
if not exist "%SystemRoot%\System32\vulkan-1.dll" goto DEPS_ALREADY_OK
if not defined LOCAL_LLAMA_WHL goto DEPS_ALREADY_OK
"%VENV_PY%" -c "import llama_cpp; raise SystemExit(0 if getattr(llama_cpp, 'llama_supports_gpu_offload', lambda: False)() else 1)" >nul 2>&1
if not errorlevel 1 goto DEPS_ALREADY_OK
echo [INFO] Atualizando llama-cpp-python para o pacote universal CPU + GPU Vulkan...
goto INSTALL_LLAMA_ONLY

:DEPS_ALREADY_OK
echo [OK] Dependencias ja instaladas. Use --reinstall, --gpu, --cuda ou --cpu se quiser alterar o backend.
goto DEPS_DONE

:DO_INSTALL
echo Atualizando pip...
"%VENV_PY%" -m pip install --upgrade pip

echo Instalando dependencias principais do AuditPDF...
"%VENV_PY%" -m pip install -e "%PIP_TARGET%"
if errorlevel 1 goto DEPS_ERR

:INSTALL_LLAMA_ONLY
echo Instalando motor de IA Local pre-compilado - llama-cpp-python...
if /i "%LLAMA_MODE%"=="cpu" goto INSTALL_LLAMA_CPU
if /i "%LLAMA_MODE%"=="cuda" goto INSTALL_LLAMA_CUDA

:: Padrao universal: Vulkan (CPU + GPU NVIDIA/AMD/Intel) quando vulkan-1.dll existe no Windows
if exist "%SystemRoot%\System32\vulkan-1.dll" goto INSTALL_LLAMA_VULKAN
if /i "%LLAMA_MODE%"=="vulkan" goto INSTALL_LLAMA_VULKAN

echo [INFO] Runtime Vulkan (vulkan-1.dll) ausente nesta estacao - instalando backend somente CPU.
goto INSTALL_LLAMA_CPU

:INSTALL_LLAMA_VULKAN
if exist ".venv\.llama_mode_cpu" del /q ".venv\.llama_mode_cpu" >nul 2>&1
if defined LOCAL_LLAMA_WHL goto INSTALL_LLAMA_VULKAN_LOCAL
echo [INFO] Baixando wheel pre-compilado Vulkan - CPU + GPU...
"%VENV_PY%" -m pip install --force-reinstall --upgrade-strategy only-if-needed llama-cpp-python --prefer-binary --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/vulkan
goto CHECK_LLAMA

:INSTALL_LLAMA_VULKAN_LOCAL
echo [INFO] Instalando wheel local universal CPU + GPU Vulkan: %LOCAL_LLAMA_WHL%
"%VENV_PY%" -m pip install --no-deps --no-index --force-reinstall "%LOCAL_LLAMA_WHL%"
goto CHECK_LLAMA

:INSTALL_LLAMA_CUDA
if exist ".venv\.llama_mode_cpu" del /q ".venv\.llama_mode_cpu" >nul 2>&1
:: Detecta automaticamente o indice CUDA compativel com a compute capability da GPU NVIDIA
set "CUDA_INDEX=%AUDITPDF_CUDA_INDEX%"
if defined CUDA_INDEX goto CUDA_INDEX_READY
for /f "usebackq delims=" %%C in (`"%VENV_PY%" -c "import re; from src.utils.system_info import detect_gpu_hardware; cap=str(detect_gpu_hardware(True).get('compute_cap','') or '').strip(); m=re.match(r'^(\d+(?:\.\d+)?)', cap); v=float(m.group(1)) if m else 0.0; print('cu130' if v>=7.5 else 'cu124')" 2^>nul`) do set "CUDA_INDEX=%%C"
:CUDA_INDEX_READY
if not defined CUDA_INDEX set "CUDA_INDEX=cu124"
echo [INFO] Instalando backend NVIDIA CUDA opcional (%CUDA_INDEX%)...
if /i "%CUDA_INDEX%"=="cu124" "%VENV_PY%" -m pip install nvidia-cuda-runtime-cu12 nvidia-cublas-cu12 >nul 2>&1
"%VENV_PY%" -m pip install --force-reinstall --upgrade-strategy only-if-needed llama-cpp-python --prefer-binary --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/%CUDA_INDEX%
goto CHECK_LLAMA

:INSTALL_LLAMA_CPU
echo [INFO] Instalando backend somente CPU - llama-cpp-python...
"%VENV_PY%" -m pip install --force-reinstall --upgrade-strategy only-if-needed llama-cpp-python --prefer-binary --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
if /i "%ARG1%"=="--cpu" echo cpu > ".venv\.llama_mode_cpu"
goto CHECK_LLAMA

:CHECK_LLAMA
"%VENV_PY%" -c "import llama_cpp; gpu=getattr(llama_cpp,'llama_supports_gpu_offload',lambda:False)(); print('[OK] llama-cpp-python', getattr(llama_cpp,'__version__',''), '| GPU offload:', gpu)"
if errorlevel 1 echo [AVISO] llama-cpp-python nao instalado. O AuditPDF operara no Modo Rapido Tesseract.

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
:: Etapa 5 - Verificar Modelos VLM Locais (Auto-Discovery)
:: -----------------------------------------------------------------------------
echo [5/6] Verificando modelos neurais VLM em models\...
"%VENV_PY%" -c "from src.config.constants import get_available_vlm_models; ms = get_available_vlm_models(); ready = [l for l, _ in ms if '(Sem Vis' not in l]; inc = [l for l, _ in ms if '(Sem Vis' in l]; print('[OK] Modelos VLM detectados em models\\: ' + ', '.join(ready) + ' - Modo Hibrido IA habilitado.' if ready else ('[AVISO] Modelos GGUF sem projetor mmproj em models\\: ' + ', '.join(inc) + ' - operando em Modo Rapido Tesseract.' if inc else '[INFO] Nenhum modelo VLM encontrado em models\\ - operando em Modo Rapido Tesseract.'))"
if errorlevel 1 echo [INFO] Nao foi possivel verificar modelos em models\ - operando em Modo Rapido Tesseract.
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
if "%IS_MAINT_FLAG%"=="1" (
    "%VENV_PY%" main.py
) else (
    "%VENV_PY%" main.py %*
)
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
