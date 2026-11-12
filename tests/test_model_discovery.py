"""
Testes unitários automatizados para o Auto-Discovery de Modelos VLM Locais.
Verifica varredura de pasta, reconhecimento de GGUF e pareamento com projetores mmproj.
"""
import pytest
from pathlib import Path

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

    # NuExtract3 deve estar no topo
    assert "NuExtract3" in models[0][0]
    assert "Ministral" in models[1][0]
