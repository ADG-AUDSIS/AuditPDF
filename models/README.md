# Modelos de Inteligência Artificial Local (`models/`)

Este diretório armazena os pesos binários quantizados (`.gguf`) e os projetores multimodais (`mmproj`) utilizados pelo **AuditPDF** no **Modo Híbrido Inteligente** (OCR com IA) e na ferramenta **Transcrição com IA**.

Os arquivos `.gguf` são ignorados pelo controle de versão via [`.gitignore`](../.gitignore) por ultrapassarem os limites de tamanho do GitHub. Caso esta pasta esteja vazia, o AuditPDF continua operando normalmente no **Modo Rápido**, utilizando apenas o **Tesseract OCR 5**.

---

## Estrutura esperada da pasta `models/`

```text
models/
├── NuExtract3-Q5_K_M.gguf                                                ← Padrão recomendado (modelo base)
├── NuExtract3-Q5_K_M-mmproj-BF16.gguf                                    ← Projetor de visão do NuExtract3
├── Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf                   ← Alternativo: Qwen3-VL-4B-Instruct
└── Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-F16.gguf        ← Projetor de visão do Qwen3-VL-4B-Instruct
```

Você precisa baixar apenas o par de arquivos do modelo que desejar usar (ou manter ambos para alternar pela interface).

---

## Como baixar e organizar os modelos recomendados

### 1. NuExtract3 → Padrão Recomendado
Modelo base multimodal quantizado em GGUF (`Q5_K_M`) com suporte a `thinking_mode` (`temperature=0.6`) e projetor multimodal `BF16`.

- Link: https://huggingface.co/numind/NuExtract3-GGUF
- Baixe e salve em `models/`:
  - `NuExtract3-Q5_K_M.gguf`
  - `mmproj-NuExtract3-BF16.gguf` → renomeie para **`NuExtract3-Q5_K_M-mmproj-BF16.gguf`**

### 2. Qwen3-VL-4B-Instruct → Alternativo
Modelo base multimodal quantizado em GGUF (`Q5_K_M`, ~2,9 GB) e projetor multimodal de visão (`mmproj-F16` / `mmproj-BF16`, ~836 MB).

- Link: https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF
- Baixe e salve em `models/` mantendo o nome original do modelo:
  - `Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf`
  - `mmproj-F16.gguf` (ou `mmproj-BF16.gguf`) → renomeie para **`Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-F16.gguf`** (ou `-mmproj-BF16.gguf`)

**Dica:** A quantização `Q5_K_M` oferece o melhor equilíbrio entre qualidade de leitura e velocidade em CPU.

---

## Detecção automática e requisitos de memória

- **Auto-Discovery:** além dos modelos recomendados acima, qualquer par válido `{Nome}.gguf` + `{Nome}-mmproj*.gguf` colocado em `models/` é detectado automaticamente pela interface do AuditPDF.
- **Memória RAM:** o carregamento de modelos VLM locais exige no mínimo **5 GB de RAM livre**. Caso não haja memória livre suficiente no momento da execução, o AuditPDF realiza *fallback* automático para o **Modo Rápido (Tesseract OCR 5)** sem travar a estação de trabalho.
- **Licenças:** os modelos baixados pelo usuário permanecem regidos pelas licenças definidas por seus respectivos autores (consulte [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md)).
