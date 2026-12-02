# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 AUDSIS-ADG-SUBAC-Controladoria Geral do Município | Prefeitura da Cidade do Rio de Janeiro
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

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
        "system_prompt": "Strictly preserve column alignment, spacing, and the original tabular structure without breaking data rows.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "STRIP_HEADERS",
        "title": "Ignorar Cabeçalhos e Rodapés",
        "description": "Remove repetições desnecessárias de brasões, numeração de páginas e cabeçalhos de processos.",
        "system_prompt": "Ignore repetitive public agency headers, institutional coats of arms, and page numbering.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "TRANSCRIBE_HAND",
        "title": "Transcrever Manuscritos e Selos",
        "description": "Força o modelo de visão a decifrar anotações marginais feitas à caneta e despachos manuais.",
        "system_prompt": "Carefully identify and transcribe marginal handwritten notes, protocol stamps, and inspector signatures.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "ASCII_DIAGRAMS",
        "title": "Converter Fluxos em ASCII",
        "description": "Transcreve organogramas e diagramas processuais para representação textual limpa em caixas ASCII.",
        "system_prompt": "Represent organization charts, process flowcharts, and decision boxes using clean ASCII text boxes and connectors.",
        "is_builtin": 1,
        "is_active": 0,
    },
    {
        "code": "FIX_PUNCTUATION",
        "title": "Normalizar Pontuação e Quebras",
        "description": "Corrige quebras de linha artificiais geradas pela margem estreita de autos digitalizados.",
        "system_prompt": "Rejoin words hyphenated across scan line breaks and normalize accounting punctuation.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "HIGHLIGHT_SIGNS",
        "title": "Mapear Assinaturas e Carimbos",
        "description": "Identifica a presença de carimbos de órgãos municipais e assinaturas de fiscais de contrato.",
        "system_prompt": "Clearly indicate in brackets the presence of [Assinatura de Fiscal] and [Carimbo Oficial de Protocolo].",
        "is_builtin": 1,
        "is_active": 0,
    },
    {
        "code": "STANDARDIZE_CURR",
        "title": "Padronização de Moeda",
        "description": "Unifica a grafia de valores monetários para o formato oficial brasileiro (R$ 1.234,56).",
        "system_prompt": "Standardize all national currency financial values in the official Brazilian format: R$ #.##0,00.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "CONSOLIDATE_MD",
        "title": "Consolidação Estruturada",
        "description": "Gera marcações de títulos (H1, H2, H3) coerentes com a hierarquia dos autos do processo.",
        "system_prompt": "Format the output in clean Markdown using hierarchical headings (# Termo, ## Cláusulas, ### Valores) while preserving legal semantics.",
        "is_builtin": 1,
        "is_active": 1,
    },
]

def seed_database() -> None:
    """Insere as 8 regras institucionais no banco e mantém seus system_prompts atualizados."""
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
            cursor.execute(
                """
                UPDATE prompt_rules
                SET title = ?, description = ?, system_prompt = ?
                WHERE code = ? AND is_builtin = 1
                  AND (title != ? OR description != ? OR system_prompt != ?)
                """,
                (
                    rule["title"],
                    rule["description"],
                    rule["system_prompt"],
                    rule["code"],
                    rule["title"],
                    rule["description"],
                    rule["system_prompt"],
                ),
            )
    logger.info("Carga inicial das 8 diretrizes de IA da CGM-Rio concluída.")
