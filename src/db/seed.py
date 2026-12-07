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
        "system_prompt": "Preserve rigorosamente o alinhamento de colunas, espaçamentos e a estrutura tabular original sem quebrar linhas de dados.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "STRIP_HEADERS",
        "title": "Ignorar Cabeçalhos e Rodapés",
        "description": "Remove repetições desnecessárias de brasões, numeração de páginas e cabeçalhos de processos.",
        "system_prompt": "Ignore cabeçalhos repetitivos de órgãos públicos, brasões institucionais e numeração de páginas.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "TRANSCRIBE_HAND",
        "title": "Transcrever Manuscritos e Selos",
        "description": "Força o modelo de visão a decifrar anotações marginais feitas à caneta e despachos manuais.",
        "system_prompt": "Identifique e transcreva cuidadosamente anotações manuscritas marginais, carimbos de protocolo e assinaturas de fiscais.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "ASCII_DIAGRAMS",
        "title": "Converter Fluxos em ASCII",
        "description": "Transcreve organogramas e diagramas processuais para representação textual limpa em caixas ASCII.",
        "system_prompt": "Represente organogramas, fluxogramas processuais e caixas de decisão usando caixas de texto ASCII limpas e conectores.",
        "is_builtin": 1,
        "is_active": 0,
    },
    {
        "code": "FIX_PUNCTUATION",
        "title": "Normalizar Pontuação e Quebras",
        "description": "Corrige quebras de linha artificiais geradas pela margem estreita de autos digitalizados.",
        "system_prompt": "Reagrupe palavras hifenizadas em quebras de linha de digitalização e normalize a pontuação contábil.",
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
        "system_prompt": "Padronize todos os valores financeiros em moeda nacional no formato oficial brasileiro: R$ #.##0,00.",
        "is_builtin": 1,
        "is_active": 1,
    },
    {
        "code": "CONSOLIDATE_MD",
        "title": "Consolidação Estruturada",
        "description": "Gera marcações de títulos (H1, H2, H3) coerentes com a hierarquia dos autos do processo.",
        "system_prompt": "Formate a saída em Markdown limpo usando hierarquia de títulos (#, ##, ###) estritamente fiel aos títulos existentes no documento, sem inventar cabeçalhos ausentes.",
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
