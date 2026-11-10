# Modelos de Inteligência Artificial Local (VLM)

Este diretório armazena os pesos binários quantizados dos modelos multimodais utilizados pelo **AuditPDF**:

1. **NuExtract3 (Padrão Recomendado)**:
   - `NuExtract3-Q5_K_M.gguf`: Modelo base multimodal quantizado em formato GGUF (`Q5_K_M`) com suporte a `thinking_mode` (`temperature=0.6`).
   - `NuExtract3-Q5_K_M-mmproj-BF16.gguf`: Projetor multimodal de visão (`mmproj-BF16`).

2. **Qwen3-VL 4B Instruct (Alternativo)**:
   - `4B.gguf` (~2,9 GB): Modelo base multimodal quantizado em formato GGUF (`Q5_K_M`).
   - `4B-mmproj.gguf` (~836 MB): Projetor multimodal de visão (`mmproj-F16`).

## Observações para Distribuição e Git

- Os arquivos `.gguf` são **ignorados no controle de versão Git** via `.gitignore` por ultrapassarem os limites máximos de armazenamento do GitHub.
- **Execução em Nova Máquina:**
  - Para utilizar o **Modo Híbrido Inteligente** (OCR com IA) ou a ferramenta **Transcrição com IA**, copie os arquivos do modelo desejado (`NuExtract3-Q5_K_M.gguf` + `NuExtract3-Q5_K_M-mmproj-BF16.gguf`, ou `4B.gguf` + `4B-mmproj.gguf`) para esta pasta (`models/`).
  - Caso os arquivos não estejam presentes, o AuditPDF opera normalmente e de forma automática no **Modo Rápido** baseado no motor Tesseract OCR 5 nativo.
