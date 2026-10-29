# Modelos de Inteligência Artificial Local (VLM)

Este diretório armazena os pesos binários quantizados do modelo multimodal **Qwen3-VL 4B Instruct** utilizado pelo **AuditPDF**:

- `4B.gguf` (~2,9 GB): Modelo base multimodal quantizado em formato GGUF (`Q5_K_M`).
- `4B-mmproj.gguf` (~836 MB): Projetor multimodal de visão (`mmproj-F16`).

## Observações para Distribuição e Git

- Os arquivos `.gguf` são **ignorados no controle de versão Git** via `.gitignore` por ultrapassarem os limites máximos de armazenamento do GitHub (~3,7 GB combinados).
- **Execução em Nova Máquina:**
  - Para utilizar o **Modo Híbrido Inteligente** (OCR com IA) ou a ferramenta **Transcrição com IA**, copie os arquivos `4B.gguf` e `4B-mmproj.gguf` para esta pasta (`models/`).
  - Caso os arquivos não estejam presentes, o AuditPDF opera normalmente e de forma automática no **Modo Rápido** baseado no motor Tesseract OCR 5 nativo.
