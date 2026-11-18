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


def test_model_labels_have_no_role_parentheses_and_keep_mmproj_warning(tmp_path):
    assert get_model_pretty_label("NuExtract3-Q5_K_M.gguf", True) == "NuExtract3 Q5_K_M"
    assert get_model_pretty_label("4B.gguf", True) == "Qwen3-VL 4B"
    assert get_model_pretty_label("meu-modelo-custom.gguf", True) == "Meu Modelo Custom"

    # Aviso técnico deve ser mantido quando faltar mmproj
    assert get_model_pretty_label("NuExtract3-Q5_K_M.gguf", False) == "NuExtract3 Q5_K_M (Sem Visão / mmproj ausente)"
    assert get_model_pretty_label("meu-modelo-custom.gguf", False) == "Meu Modelo Custom (Sem Visão / mmproj ausente)"

    for label in [
        get_model_pretty_label("NuExtract3-Q5_K_M.gguf", True),
        get_model_pretty_label("4B.gguf", True),
        get_model_pretty_label("meu-modelo-custom.gguf", True),
    ]:
        for forbidden in ("Oficial CGM-Rio", "Alternativo", "Personalizado", "Recomendado", "("):
            assert forbidden not in label

    # Fallback de diretório vazio também não deve ter parênteses
    empty_dir = tmp_path / "empty_models"
    empty_dir.mkdir()
    fallback_models = discover_vlm_models(empty_dir)
    assert fallback_models == [
        ("NuExtract3 Q5_K_M", "models/NuExtract3-Q5_K_M.gguf"),
        ("Qwen3-VL 4B", "models/4B.gguf"),
    ]
