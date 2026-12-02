# Modelos de Inteligência Artificial Local (`models/`)

Este diretório armazena os pesos binários quantizados (`.gguf`) e os projetores multimodais (`mmproj`) utilizados pelo **AuditPDF** no **Modo Híbrido Inteligente** (OCR com IA) e na ferramenta **Transcrição com IA**.

Os arquivos `.gguf` são ignorados pelo controle de versão via [`.gitignore`](../.gitignore) por ultrapassarem os limites de tamanho do GitHub. Caso esta pasta esteja vazia, o AuditPDF continua operando normalmente no **Modo Rápido**, utilizando apenas o **Tesseract OCR 5**.

---

## Estrutura esperada da pasta `models/`

```text
models/
├── NuExtract3-Q5_K_M.gguf                                                ← Padrão recomendado (modelo base)
├── NuExtract3-Q5_K_M-mmproj-BF16.gguf                                    ← Projetor de visão do NuExtract3
├── Qwen3.5-4B-UD-Q4_K_XL.gguf                                            ← Alternativo: Qwen3.5-4B
└── Qwen3.5-4B-UD-Q4_K_XL-mmproj-BF16.gguf                                ← Projetor de visão do Qwen3.5-4B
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

### 2. Qwen3.5-4B → Alternativo
Modelo base multimodal quantizado em GGUF (`UD-Q4_K_XL` Unsloth Dynamic, ~2,8 GB) e projetor multimodal de visão (`mmproj-BF16` / `mmproj-F16`, ~644 MB).

- Link: https://huggingface.co/unsloth/Qwen3.5-4B-GGUF
- Baixe e salve em `models/` mantendo o nome original do modelo:
  - `Qwen3.5-4B-UD-Q4_K_XL.gguf`
  - `mmproj-BF16.gguf` (ou `mmproj-F16.gguf`) → renomeie para **`Qwen3.5-4B-UD-Q4_K_XL-mmproj-BF16.gguf`** (ou `-mmproj-F16.gguf`)

**Dica:** A quantização `Q5_K_M` (no NuExtract3) e a `UD-Q4_K_XL` (Unsloth Dynamic no Qwen3.5-4B) oferecem ótimo equilíbrio entre qualidade de leitura e velocidade em CPU.

---

## Detecção automática e requisitos de memória

- **Auto-Discovery:** além dos modelos recomendados acima, qualquer par válido `{Nome}.gguf` + `{Nome}-mmproj*.gguf` colocado em `models/` é detectado automaticamente pela interface do AuditPDF.
- **Memória RAM:** o carregamento de modelos VLM locais exige no mínimo **5 GB de RAM livre**. Caso não haja memória livre suficiente no momento da execução, o AuditPDF realiza *fallback* automático para o **Modo Rápido (Tesseract OCR 5)** sem travar a estação de trabalho.
- **Licenças:** os modelos baixados pelo usuário permanecem regidos pelas licenças definidas por seus respectivos autores (consulte [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md)).
