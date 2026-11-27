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
Testes unitários automatizados para o Auto-Discovery de Modelos VLM Locais.
Verifica varredura de pasta, reconhecimento de GGUF e pareamento com projetores mmproj.
"""
from src.engines.model_discovery import (
    is_valid_gguf,
    find_matching_mmproj,
    get_model_pretty_label,
    discover_vlm_models,
    GGUF_MAGIC,
)


def test_is_valid_gguf_with_mock_files(tmp_path):
    valid_file = tmp_path / "model.gguf"
    valid_file.write_bytes(GGUF_MAGIC + b"\x00" * 100)

    invalid_file = tmp_path / "fake.gguf"
    invalid_file.write_bytes(b"NOTGGUF")

    assert is_valid_gguf(valid_file) is True
    assert is_valid_gguf(invalid_file) is False


def test_find_matching_mmproj(tmp_path):
    model = tmp_path / "NuExtract3-Q5_K_M.gguf"
    model.write_bytes(GGUF_MAGIC + b"\x00" * 10)

    mmproj = tmp_path / "NuExtract3-Q5_K_M-mmproj-BF16.gguf"
    mmproj.write_bytes(GGUF_MAGIC + b"\x00" * 10)

    matched = find_matching_mmproj(model, tmp_path)
    assert matched is not None
    assert matched.name == mmproj.name


def test_discover_vlm_models_auto_discovery(tmp_path):
    # Cria dois modelos válidos com cabeçalho GGUF
    m1 = tmp_path / "NuExtract3-Q5_K_M.gguf"
    m1.write_bytes(GGUF_MAGIC + b"\x00" * 10)
    p1 = tmp_path / "NuExtract3-Q5_K_M-mmproj-BF16.gguf"
    p1.write_bytes(GGUF_MAGIC + b"\x00" * 10)

    m2 = tmp_path / "Ministral-3B.gguf"
    m2.write_bytes(GGUF_MAGIC + b"\x00" * 10)
    p2 = tmp_path / "Ministral-3B-mmproj.gguf"
    p2.write_bytes(GGUF_MAGIC + b"\x00" * 10)

    models = discover_vlm_models(tmp_path)
    assert len(models) == 2

    # Ordenação por nome real (M antes de N) quando ambos possuem mmproj
    assert models[0][0] == "Ministral-3B"
    assert models[1][0] == "NuExtract3-Q5_K_M"


def test_model_labels_use_actual_filename_and_keep_mmproj_warning(tmp_path):
    assert get_model_pretty_label("NuExtract3-Q5_K_M.gguf", True) == "NuExtract3-Q5_K_M"
    assert get_model_pretty_label("GLM-OCR-Q8_0.gguf", True) == "GLM-OCR-Q8_0"
    assert get_model_pretty_label("Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf", True) == "Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M"
    assert get_model_pretty_label("meu-modelo-custom.gguf", True) == "meu-modelo-custom"

    # Aviso técnico deve ser mantido quando faltar mmproj
    assert get_model_pretty_label("NuExtract3-Q5_K_M.gguf", False) == "NuExtract3-Q5_K_M (Sem Visão / mmproj ausente)"
    assert get_model_pretty_label("meu-modelo-custom.gguf", False) == "meu-modelo-custom (Sem Visão / mmproj ausente)"

    for label in [
        get_model_pretty_label("NuExtract3-Q5_K_M.gguf", True),
        get_model_pretty_label("GLM-OCR-Q8_0.gguf", True),
        get_model_pretty_label("meu-modelo-custom.gguf", True),
    ]:
        for forbidden in ("Oficial CGM-Rio", "Alternativo", "Personalizado", "Recomendado", "("):
            assert forbidden not in label

    # Diretório vazio não deve injetar modelos hardcoded inexistentes
    empty_dir = tmp_path / "empty_models"
    empty_dir.mkdir()
    assert discover_vlm_models(empty_dir) == []


def test_discover_vlm_models_caches_unchanged_dir_and_avoids_log_spam(tmp_path, caplog):
    import logging

    models_dir = tmp_path / "models_cache"
    models_dir.mkdir()
    (models_dir / "Alpha-OCR.gguf").write_bytes(b"GGUF\x03\x00\x00\x00")
    (models_dir / "Alpha-OCR-mmproj.gguf").write_bytes(b"GGUF\x03\x00\x00\x00")

    with caplog.at_level(logging.INFO, logger="AuditPDF.ModelDiscovery"):
        first = discover_vlm_models(models_dir)
        second = discover_vlm_models(models_dir)
        third = discover_vlm_models(models_dir)

    assert first == [("Alpha-OCR", str((models_dir / "Alpha-OCR.gguf").resolve()))]
    assert second == first
    assert third == first

    info_msgs = [r.message for r in caplog.records if r.levelno == logging.INFO and "Modelos VLM descobertos" in r.message]
    assert len(info_msgs) == 1

    # Ao adicionar um novo modelo válido, o cache deve invalidar e registrar o novo estado uma vez
    caplog.clear()
    (models_dir / "Beta-VLM.gguf").write_bytes(b"GGUF\x03\x00\x00\x00")
    with caplog.at_level(logging.INFO, logger="AuditPDF.ModelDiscovery"):
        updated = discover_vlm_models(models_dir)

    assert len(updated) == 2
    info_msgs_after = [r.message for r in caplog.records if r.levelno == logging.INFO and "Modelos VLM descobertos" in r.message]
    assert len(info_msgs_after) == 1


def test_discover_qwen3_vl_original_filenames(tmp_path):
    """Garante que Qwen3-VL-4B-Instruct seja reconhecido pelo nome original sem alias hardcoded."""
    models_dir = tmp_path / "models_qwen"
    models_dir.mkdir()

    m1 = models_dir / "Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf"
    p1 = models_dir / "Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-F16.gguf"
    m2 = models_dir / "Qwen3-VL-4B-Instruct-Q5_K_M.gguf"
    p2 = models_dir / "Qwen3-VL-4B-Instruct-Q5_K_M-mmproj-BF16.gguf"

    for f in (m1, p1, m2, p2):
        f.write_bytes(GGUF_MAGIC + b"\x00" * 16)

    assert find_matching_mmproj(m1, models_dir) == p1
    assert find_matching_mmproj(m2, models_dir) == p2

    discovered = discover_vlm_models(models_dir)
    assert discovered == [
        (
            "Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M",
            str(m1.resolve()),
        ),
        (
            "Qwen3-VL-4B-Instruct-Q5_K_M",
            str(m2.resolve()),
        ),
    ]


def test_corrupted_gguf_header_rejected_and_multifamily_mmproj_disambiguation(tmp_path):
    """Rejeita GGUF truncado/corrompido e não pareia mmproj de família diferente."""
    corrupted = tmp_path / "corrompido.gguf"
    corrupted.write_bytes(b"GGU")  # menor que 4 bytes
    assert is_valid_gguf(corrupted) is False

    bad_ver = tmp_path / "versao_invalida.gguf"
    bad_ver.write_bytes(b"GGUF\x63\x00\x00\x00" + b"\x00" * 16)  # versão 99 inválida
    assert is_valid_gguf(bad_ver) is False

    model_a = tmp_path / "Qwen3-VL-4B-Q5_K_M.gguf"
    model_b = tmp_path / "Ministral-3B-Q5_K_M.gguf"
    mmproj_b = tmp_path / "Ministral-3B-Q5_K_M-mmproj-F16.gguf"
    for f in (model_a, model_b, mmproj_b):
        f.write_bytes(b"GGUF\x03\x00\x00\x00" + b"\x00" * 16)

    assert find_matching_mmproj(model_a, tmp_path) is None
    assert find_matching_mmproj(model_b, tmp_path) == mmproj_b
