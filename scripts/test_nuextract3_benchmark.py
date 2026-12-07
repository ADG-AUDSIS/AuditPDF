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
Script de Benchmark Comparativo A/B de Modelos VLM Locais (Auto-Discovery em models/).
Avalia dinamicamente os modelos GGUF com projetor multimodal disponíveis na pasta models/
(incluindo modo Non-Thinking e, quando aplicável, Thinking 0.6).

Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Adiciona a raiz do projeto ao sys.path para importação de src
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config.constants import get_available_vlm_models  # noqa: E402
from src.core.memory_governor import MemoryGovernor  # noqa: E402
from src.engines.local_ai_engine import (  # noqa: E402
    VLMSession,
    resolve_mmproj_path,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("Benchmark")


def create_synthetic_audit_crop() -> np.ndarray:
    """
    Gera recorte sintético de processo administrativo da CGM-Rio contendo:
    - Cabeçalho institucional
    - Número de processo SEI
    - Razão Social e CNPJ
    - Valor contábil em moeda brasileira (R$)
    - Data e carimbo de conformidade
    """
    img_w, img_h = 700, 260
    img = Image.new("RGB", (img_w, img_h), color="#ffffff")
    draw = ImageDraw.Draw(img)

    font_title = font_body = font_stamp = None
    for font_name in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            font_title = ImageFont.truetype(font_name, 20)
            font_body = ImageFont.truetype(font_name, 16)
            font_stamp = ImageFont.truetype(font_name, 18)
            break
        except Exception:
            continue
    if font_title is None:
        font_title = ImageFont.load_default()
        font_body = ImageFont.load_default()
        font_stamp = ImageFont.load_default()

    # Cabeçalho institucional
    draw.text((20, 15), "CONTROLADORIA GERAL DO MUNICÍPIO - CGM-RIO", fill="#293241", font=font_title)
    draw.line([(20, 42), (680, 42)], fill="#3d5a80", width=2)

    # Dados documentais
    lines = [
        "Processo Administrativo: 01/002.345/2026",
        "Credor: Carioca Engenharia e Obras Ltda",
        "CNPJ: 42.498.600/0001-71",
        "Valor Empenhado: R$ 124.500,00",
        "Data da Liquidação: 15/03/2026",
    ]
    y = 55
    for line in lines:
        draw.text((25, y), line, fill="#1e2530", font=font_body)
        y += 26

    # Carimbo retangular de auditoria
    draw.rectangle([(450, 80), (670, 180)], outline="#293241", width=2)
    draw.text((470, 100), "AUDITADO E CONFORME", fill="#293241", font=font_stamp)
    draw.text((495, 135), "CGM-RIO / 2026", fill="#293241", font=font_stamp)

    return np.array(img)


def evaluate_transcription(text: str) -> dict[str, Any]:
    """Avalia conformidade, extração de entidades-chave e detecção de tags proibidas."""
    text_upper = text.upper()

    key_entities = {
        "cgm": "CGM" in text_upper,
        "processo": "01/002.345/2026" in text or "01/002" in text,
        "cnpj": "42.498.600/0001-71" in text or "42.498.600" in text,
        "valor": "124.500,00" in text or "124.500" in text or "124500" in text,
        "data": "15/03/2026" in text or "15/03" in text,
        "carimbo": "AUDITADO" in text_upper or "CONFORME" in text_upper,
    }

    # Verificação de vazamento de tags proibidas
    forbidden_html = ["<table", "<tr>", "<td>", "<br", "<figure", "<img"]
    has_forbidden_html = any(tag in text.lower() for tag in forbidden_html)
    has_thinking_tags = "<think>" in text.lower() or "</think>" in text.lower()

    score = sum(1 for v in key_entities.values() if v)

    return {
        "score": score,
        "max_score": len(key_entities),
        "entities": key_entities,
        "has_forbidden_html": has_forbidden_html,
        "has_thinking_tags": has_thinking_tags,
    }


def run_benchmark_configuration(
    name: str,
    model_path: str,
    mmproj_path: str,
    thinking_mode: bool,
    crop_rgb: np.ndarray,
) -> dict[str, Any]:
    """Executa a inferência e coleta métricas de desempenho e acurácia para uma configuração."""
    logger.info(f"--- Iniciando teste: {name} ---")

    m_file = Path(model_path) if model_path else None
    if m_file is not None and not m_file.is_absolute():
        m_file = ROOT_DIR / m_file
    p_file = Path(mmproj_path) if mmproj_path else None
    if p_file is not None and not p_file.is_absolute():
        p_file = ROOT_DIR / p_file
    if m_file is None or p_file is None or not m_file.is_file() or not p_file.is_file():
        logger.warning(f"Arquivos do modelo ausentes para {name}: {m_file} ou {p_file}")
        return {
            "name": name,
            "status": "SKIP",
            "reason": f"Arquivos GGUF ausentes: {m_file.name if m_file else None} / {p_file.name if p_file else None}",
        }

    rss_init = MemoryGovernor.get_current_rss_mb()
    t_load_start = time.time()

    try:
        with VLMSession(
            model_path=m_file,
            mmproj_path=p_file,
            require_available_ram=False,
        ) as session:
            t_load = time.time() - t_load_start
            rss_loaded = MemoryGovernor.get_current_rss_mb()
            model_ram_delta = max(0.0, rss_loaded - rss_init)

            logger.info(f"[{name}] Modelo carregado em {t_load:.2f}s. Delta RAM: {model_ram_delta:.1f} MB.")

            # Executa transcrição de recorte
            t_inf_start = time.time()
            transcription = session.transcribe_crop(
                crop_rgb=crop_rgb,
                tesseract_hint="Processo 01/002.345/2026 CNPJ 42.498.600/0001-71 R$ 124.500,00",
                label="impresso",
                thinking_mode=thinking_mode,
            )
            t_inference = time.time() - t_inf_start
            rss_peak = MemoryGovernor.get_current_rss_mb()

        # Pós-encerramento da sessão
        rss_after_close = MemoryGovernor.get_current_rss_mb()
        eval_result = evaluate_transcription(transcription)

        logger.info(
            f"[{name}] Inferência: {t_inference:.2f}s | Score: {eval_result['score']}/{eval_result['max_score']} "
            f"| HTML Proibido: {eval_result['has_forbidden_html']} | Think Tags: {eval_result['has_thinking_tags']}"
        )

        return {
            "name": name,
            "status": "SUCCESS",
            "model_path": str(m_file.name),
            "mmproj_path": str(p_file.name),
            "thinking_mode": thinking_mode,
            "load_time_sec": round(t_load, 2),
            "inference_time_sec": round(t_inference, 2),
            "model_ram_delta_mb": round(model_ram_delta, 1),
            "rss_peak_mb": round(rss_peak, 1),
            "rss_freed_mb": round(max(0.0, rss_peak - rss_after_close), 1),
            "output_chars": len(transcription),
            "evaluation": eval_result,
            "transcription": transcription,
        }
    except Exception as exc:
        logger.error(f"Erro ao executar {name}: {exc}", exc_info=True)
        return {
            "name": name,
            "status": "ERROR",
            "error": str(exc),
        }


def run_all_benchmarks() -> list[dict[str, Any]]:
    """Executa a suíte comparativa completa A/B sobre os modelos descobertos em models/."""
    crop_rgb = create_synthetic_audit_crop()

    discovered = [
        (label, rel_path)
        for label, rel_path in get_available_vlm_models()
        if "(Sem Visão" not in label
    ]
    if not discovered:
        logger.warning("Nenhum modelo VLM completo (.gguf + mmproj) encontrado em models/.")
        return []

    configs: list[dict[str, Any]] = []
    for label, rel_path in discovered:
        resolved_mmproj = resolve_mmproj_path(rel_path)
        if resolved_mmproj is None:
            logger.warning(f"Projetor mmproj não localizado para {rel_path}; pulando configuração.")
            continue
        mmproj = str(resolved_mmproj)
        configs.append(
            {
                "name": f"{label} (Non-Thinking)",
                "model_path": rel_path,
                "mmproj_path": mmproj,
                "thinking_mode": False,
            }
        )
        if "nuextract" in label.lower() or "thinking" in label.lower():
            configs.append(
                {
                    "name": f"{label} (Thinking 0.6)",
                    "model_path": rel_path,
                    "mmproj_path": mmproj,
                    "thinking_mode": True,
                }
            )

    results = []
    for cfg in configs:
        res = run_benchmark_configuration(
            name=cfg["name"],
            model_path=cfg["model_path"],
            mmproj_path=cfg["mmproj_path"],
            thinking_mode=cfg["thinking_mode"],
            crop_rgb=crop_rgb,
        )
        results.append(res)
        time.sleep(1)

    return results


def print_comparison_table(results: list[dict[str, Any]]) -> str:
    """Formata e imprime a tabela comparativa."""
    header = (
        "| Configuração | Status | Inferência (s) | RAM Modelo (MB) | Entidades (Score) | Sem HTML Tags | Sem Think Tags |\n"
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |\n"
    )
    rows = []
    for r in results:
        if r.get("status") == "SUCCESS":
            ev = r["evaluation"]
            score_str = f"{ev['score']}/{ev['max_score']}"
            no_html = "✅" if not ev["has_forbidden_html"] else "❌"
            no_think = "✅" if not ev["has_thinking_tags"] else "❌"
            rows.append(
                f"| {r['name']} | OK | {r['inference_time_sec']:.2f}s | {r['model_ram_delta_mb']} MB | {score_str} | {no_html} | {no_think} |"
            )
        else:
            rows.append(
                f"| {r['name']} | {r.get('status')} | - | - | - | - | - |"
            )

    table_md = header + "\n".join(rows)
    return table_md


def main():
    logger.info("=================================================================")
    logger.info("AUDITPDF - BENCHMARK COMPARATIVO A/B DE MODELOS MULTIMODAIS (VLM)")
    logger.info("CGM-Rio / ADG / SUBAC")
    logger.info("=================================================================")

    results = run_all_benchmarks()

    print("\n" + "=" * 80)
    print("RELATÓRIO COMPARATIVO CONSOLIDADO (A/B BENCHMARK)")
    print("=" * 80)
    table_md = print_comparison_table(results)
    print(table_md)
    print("=" * 80 + "\n")

    for r in results:
        if r.get("status") == "SUCCESS":
            print(f"\n--- Transcrição Obtida: {r['name']} ---")
            print(r.get("transcription", ""))
            print("-" * 50)

    # Grava relatório JSON atomicamente
    from src.utils.atomic_io import write_text_atomic
    out_file = ROOT_DIR / "scripts" / "benchmark_results.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(out_file, json.dumps(results, indent=2, ensure_ascii=False))
    logger.info(f"Resultados completos salvos em: {out_file}")


if __name__ == "__main__":
    main()
