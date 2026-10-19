# AuditPDF — Solução Unificada de Edição de PDF, OCR e IA Local
### Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)
#### Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC) — Plano de Ação 2026

---

## 1. Visão Geral

O **AuditPDF** é um aplicativo desktop corporativo *standalone*, unificado e **100% offline**, desenvolvido especificamente para os auditores e técnicos da CGM-Rio. A solução consolida e substitui com alto rendimento os sistemas legados *Fiel Conversor* e *OCR-IA*, eliminando vulnerabilidades de vazamento de dados na nuvem (LGPD) e resolvendo problemas críticos de integridade contábil em demonstrativos de despesas.

### Destaques e Diferenciais
- **100% On-Premise e Offline (RNF01):** Zero telemetria, zero sockets de rede e zero APIs externas. Conforme a LGPD (Lei nº 13.709/2018).
- **Teto de Memória RAM (< 2,0 GB) (RNF03):** Processamento streaming de autos volumosos (100 a 5.000 páginas) fracionados em lotes rígidos de **50 páginas** (`ChunkStreamer`), com acionamento forçado de liberação de memória (`MemoryGovernor`).
- **Calculabilidade Contábil Imediata (RF02):** Tabelas extraídas para o Microsoft Excel (`.xlsx`) com tipagem numérica nativa `float` IEEE-754 e formatação monetária oficial (`R$ #.##0,00`), tornando colunas instantaneamente operáveis via `=SOMA()`.
- **Preservação Sem Perdas (Lossless) (RF01 / RF04):** Operações estruturais (juntar, dividir, rotacionar, recortar) sem recompressão com perdas. Camada de texto oculta indexável em padrão ISO 19005 (PDF/A).
- **AuditNER & Validação Módulo 11 (RF08):** Localização automática com destaque visual de CPFs e CNPJs validados matematicamente pelo algoritmo do Módulo 11 da Receita Federal, datas e valores em Reais, com suporte a tarjamento digital definitivo (*redaction*).
- **IA Local Multimodal Sob Demanda (RF09):** Transcrição de manuscritos e carimbos via modelo VLM local quantizado (Qwen2.5-VL 3B GGUF) com descarregamento dinâmico imediato da memória RAM.
- **Design System CGM-Rio & Stirling-PDF:** Interface moderna em 4 colunas desacopladas com padrão *Drawer* (*slide-out/slide-in*) e **14 ferramentas especializadas**.
- **Trilha de Auditoria Imutável (RNF06):** Registro sequencial em SQLite WAL (`auditpdf_workspace.db`) com hash criptográfico SHA-256 e tempo de execução.

---

## 2. Requisitos de Sistema

- **Sistema Operacional:** Windows 10 (Build 1909+) ou Windows 11 (64-bit).
- **Processador:** Intel Core i3 / AMD Ryzen 3 ou superior (x86_64 com SSE4.2 / AVX2).
- **Memória RAM:** 4 GB física mínima (Recomendado: 8 GB ou mais).
- **Armazenamento:** 2 GB livres em disco.
- **Privilégios:** **Usuário Padrão** (Não requer privilégios de Administrador / sem tela UAC).

---

## 3. Instalação e Execução em Ambiente de Desenvolvimento

### 3.1 Clonar o Repositório e Configurar Ambiente
```bash
git clone https://github.com/CGM-Rio/AuditPDF.git
cd AuditPDF

# Criar ambiente virtual Python 3.12+
python -m venv .venv
.venv\Scripts\activate

# Instalar dependências do projeto
pip install -e .
```

### 3.2 Executar a Aplicação
```bash
python main.py
```

### 3.3 Rodar a Suíte de Testes Automatizados
```bash
# Executa todos os testes unitários, de estresse e ponta a ponta (E2E)
python -m pytest tests -v
```

---

## 4. Estrutura do Projeto

```
AuditPDF/
├── main.py                           # Ponto de entrada: bootstrap Qt6 e crash handler
├── pyproject.toml                    # Configuração de build e dependências
├── AGENT.md                          # Guia mestre de implementação autônoma
├── resources/                        # Folha de estilos QSS e ícones
├── src/
│   ├── config/                       # Constantes de hardware e settings
│   ├── core/                         # Streaming (50 pgs), memória RAM e JobController
│   ├── db/                           # SQLite WAL, schema, seed e trilha imutável
│   ├── engines/                      # PyMuPDF, Tesseract 5, OpenCV, openpyxl, AuditNER e llama-cpp
│   ├── ui/                           # Interface PySide6 (NavRail, Library, Stage, Drawers)
│   └── utils/                        # Formatadores, hasher SHA-256 e auxiliares de imagem
└── tests/                            # 16 testes automatizados (E2E, limites, Módulo 11, tabelas)
```

---

## 5. Licença e Direitos Autorais

Distribuído sob a licença institucional **GNU AGPL v3+** para uso exclusivo no âmbito da **Prefeitura da Cidade do Rio de Janeiro** e órgãos de controle público.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
