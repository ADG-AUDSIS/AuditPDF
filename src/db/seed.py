"""
Carga inicial (Seed) das 8 Diretrizes Oficiais de Inteligência Artificial da CGM-Rio.
Herdadas do projeto OCR-IA e formalizadas no SAD v1.0.
"""
import logging
from src.db.connection import get_db_cursor

logger = logging.getLogger("AuditPDF.Seed")

BUILTIN_PROMPT_RULES = [
    {
        "code": "KEEP_LAYOUT",
        "title": "Preservar Layout de Tabelas",
        "description": "Obriga a IA a respeitar rigorosamente o alinhamento visual de colunas e dados contábeis.",
        "system_prompt": "Mantenha rigorosamente o alinhamento de colunas, espaçamentos e a estrutura tabular original sem quebrar linhas de dados.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "STRIP_HEADERS",
        "title": "Ignorar Cabeçalhos e Rodapés",
        "description": "Remove repetições desnecessárias de brasões, numeração de páginas e cabeçalhos de processos.",
        "system_prompt": "Ignore cabeçalhos repetitivos de órgãos públicos, brasões institucionais e numerações de folhas de processo.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "TRANSCRIBE_HAND",
        "title": "Transcrever Manuscritos e Selos",
        "description": "Força o modelo de visão a decifrar anotações marginais feitas à caneta e despachos manuais.",
        "system_prompt": "Identifique e transcreva cuidadosamente anotações manuscritas marginais, carimbos de protocolo e assinaturas dos fiscais.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "ASCII_DIAGRAMS",
        "title": "Converter Fluxos em ASCII",
        "description": "Transcreve organogramas e diagramas processuais para representação textual limpa em caixas ASCII.",
        "system_prompt": "Represente organogramas, fluxogramas de processo e caixas de decisão utilizando caixas e conectores de texto ASCII.",
        "is_builtin": 1,
        "is_active": 0,
    },
    {
        "code": "FIX_PUNCTUATION",
        "title": "Normalizar Pontuação e Quebras",
        "description": "Corrige quebras de linha artificiais geradas pela margem estreita de autos digitalizados.",
        "system_prompt": "Reúna palavras hifenizadas incorretamente na quebra de linha de escaneamento e normalize a pontuação contábil.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "HIGHLIGHT_SIGNS",
        "title": "Mapear Assinaturas e Carimbos",
        "description": "Identifica a presença de carimbos de órgãos municipais e assinaturas de fiscais de contrato.",
        "system_prompt": "Indique claramente entre colchetes a presença de [Assinatura de Fiscal] e [Carimbo Oficial de Protocolo].",
        "is_builtin": 1,
        "is_active": 0,
    },
    {
        "code": "STANDARDIZE_CURR",
        "title": "Padronização de Moeda",
        "description": "Unifica a grafia de valores monetários para o formato oficial brasileiro (R$ 1.234,56).",
        "system_prompt": "Padronize todos os valores financeiros em moeda corrente nacional no formato brasileiro oficial: R$ #.##0,00.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "CONSOLIDATE_MD",
        "title": "Consolidação Estruturada",
        "description": "Gera marcações de títulos (H1, H2, H3) coerentes com a hierarquia dos autos do processo.",
        "system_prompt": "Formate a saída em Markdown limpo utilizando títulos hierárquicos (# Termo, ## Cláusulas, ### Valores) preservando a semântica jurídica.",
        "is_builtin": 1,
        "is_active": 1,
    },
]

def seed_database() -> None:
    """Insere as 8 regras institucionais no banco caso ainda não existam."""
    with get_db_cursor() as cursor:
        for rule in BUILTIN_PROMPT_RULES:
            cursor.execute(
                """
                INSERT OR IGNORE INTO prompt_rules (code, title, description, system_prompt, is_builtin, is_active)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    rule["code"],
                    rule["title"],
                    rule["description"],
                    rule["system_prompt"],
                    rule["is_builtin"],
                    rule["is_active"],
                ),
            )
    logger.info("Carga inicial das 8 diretrizes de IA da CGM-Rio concluída.")
