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
Testes de runtime empacotado (frozen), Tesseract embutido (TESSDATA_PREFIX)
e descoberta multi-diretório de modelos VLM locais.
"""
import os
from pathlib import Path

import pytesseract

import src.config.constants as constants
from src.config.settings import settings


def test_official_catalog_has_three_tools_without_tables():
    assert set(constants.TOOLS_CATALOG.keys()) == {"ocr", "local-ai", "auditner"}
    assert "tables" not in constants.TOOLS_CATALOG


def test_bundled_tesseract_takes_precedence_and_sets_tessdata_prefix(tmp_path, monkeypatch):
    bundled_dir = tmp_path / "tesseract"
    tessdata_dir = bundled_dir / "tessdata"
    tessdata_dir.mkdir(parents=True)
    exe_path = bundled_dir / "tesseract.exe"
    exe_path.write_bytes(b"MZ")
    (tessdata_dir / "por.traineddata").write_bytes(b"dummy")

    monkeypatch.setattr(constants, "BUNDLED_TESSERACT_DIR", bundled_dir)
    monkeypatch.setattr(constants, "APP_DIR", tmp_path)
    monkeypatch.setattr(settings, "tesseract_cmd_path", "")
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)

    orig_cmd = pytesseract.pytesseract.tesseract_cmd
    try:
        resolved = constants.configure_tesseract_runtime()
        assert resolved is not None
        assert Path(resolved).resolve() == exe_path.resolve()
        assert Path(pytesseract.pytesseract.tesseract_cmd).resolve() == exe_path.resolve()
        assert Path(os.environ["TESSDATA_PREFIX"]).resolve() == tessdata_dir.resolve()
    finally:
        pytesseract.pytesseract.tesseract_cmd = orig_cmd


def test_vlm_discovery_combines_app_and_user_models_dirs(tmp_path, monkeypatch):
    app_models = tmp_path / "app_models"
    user_models = tmp_path / "user_models"
    app_models.mkdir()
    user_models.mkdir()

    m1 = app_models / "NuExtract3-Q5_K_M.gguf"
    m1_mm = app_models / "NuExtract3-Q5_K_M-mmproj-BF16.gguf"
    m2 = user_models / "Qwen3.5-4B-UD-Q4_K_XL.gguf"
    m2_mm = user_models / "Qwen3.5-4B-UD-Q4_K_XL-mmproj-BF16.gguf"
    for f in (m1, m1_mm, m2, m2_mm):
        f.write_bytes(b"GGUF\x03\x00\x00\x00" + b"\x00" * 32)

    monkeypatch.setattr(constants, "BASE_DIR", tmp_path)
    monkeypatch.setattr(constants, "MODELS_DIR", app_models)
    monkeypatch.setattr(constants, "USER_MODELS_DIR", user_models)

    found = constants.get_available_vlm_models()
    labels = [lbl for lbl, _ in found]
    assert "NuExtract3-Q5_K_M" in labels
    assert "Qwen3.5-4B-UD-Q4_K_XL" in labels

    assert constants.resolve_model_path("Qwen3.5-4B-UD-Q4_K_XL.gguf") == m2
    assert constants.resolve_mmproj_path(m2) == m2_mm


def test_resolve_platform_user_dirs_windows_and_linux_xdg(tmp_path):
    win_profile, win_temp = constants.resolve_platform_user_dirs(
        platform_name="win32",
        env={"APPDATA": str(tmp_path / "roaming"), "LOCALAPPDATA": str(tmp_path / "local")},
        home=tmp_path,
    )
    assert win_profile == tmp_path / "roaming" / "CGM-Rio" / "AuditPDF"
    assert win_temp == tmp_path / "local" / "Temp" / "AuditPDF"

    lin_profile_def, lin_temp_def = constants.resolve_platform_user_dirs(
        platform_name="linux",
        env={},
        home=tmp_path,
    )
    assert lin_profile_def == tmp_path / ".local" / "share" / "auditpdf"
    assert lin_temp_def == tmp_path / ".cache" / "auditpdf" / "tmp"

    lin_profile_xdg, lin_temp_xdg = constants.resolve_platform_user_dirs(
        platform_name="linux",
        env={"XDG_DATA_HOME": str(tmp_path / "xdg_data"), "XDG_CACHE_HOME": str(tmp_path / "xdg_cache")},
        home=tmp_path,
    )
    assert lin_profile_xdg == tmp_path / "xdg_data" / "auditpdf"
    assert lin_temp_xdg == tmp_path / "xdg_cache" / "auditpdf" / "tmp"


def test_bundled_tesseract_linux_binary_without_exe_extension(tmp_path, monkeypatch):
    bundled_dir = tmp_path / "tesseract"
    tessdata_dir = bundled_dir / "tessdata"
    tessdata_dir.mkdir(parents=True)
    bin_path = bundled_dir / "tesseract"
    bin_path.write_bytes(b"\x7fELF")
    (tessdata_dir / "por.traineddata").write_bytes(b"dummy")

    monkeypatch.setattr(constants, "BUNDLED_TESSERACT_DIR", bundled_dir)
    monkeypatch.setattr(constants, "APP_DIR", tmp_path)
    monkeypatch.setattr(settings, "tesseract_cmd_path", "")
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)

    resolved_cmd = constants.resolve_tesseract_cmd()
    assert resolved_cmd is not None
    assert Path(resolved_cmd).resolve() == bin_path.resolve()
    assert constants.resolve_tessdata_dir(resolved_cmd).resolve() == tessdata_dir.resolve()


def test_resolve_ggml_lib_paths_linux_versioned_so(tmp_path, monkeypatch):
    import types

    import src.engines.local_ai_engine as lae

    lib_dir = tmp_path / "llama_cpp" / "lib"
    lib_dir.mkdir(parents=True)
    ggml_so = lib_dir / "libggml.so.0"
    base_so = lib_dir / "libggml-base.so.0"
    ggml_so.write_bytes(b"\x7fELF")
    base_so.write_bytes(b"\x7fELF")

    fake_mod = types.SimpleNamespace(__file__=str(tmp_path / "llama_cpp" / "__init__.py"))
    monkeypatch.setattr(lae.sys, "platform", "linux")

    resolved_ggml, resolved_base = lae._resolve_ggml_lib_paths(fake_mod)
    assert resolved_ggml == ggml_so
    assert resolved_base == base_so


def test_secrets_dpapi_returns_none_gracefully_on_non_windows(monkeypatch):
    import src.config.secrets as secrets

    monkeypatch.setattr(secrets.os, "name", "posix")
    assert secrets._dpapi_protect("sk-test-secret") is None
    assert secrets._dpapi_unprotect("ZmFrZQ==") is None


def test_packaging_installers_and_docs_share_consistent_qwen35_metadata():
    """Instaladores, scripts Linux/Windows e docs devem apontar para Qwen3.5-4B UD-Q4_K_XL sem Qwen3-VL."""
    root = Path(__file__).resolve().parent.parent
    iss = (root / "packaging" / "auditpdf.iss").read_text(encoding="utf-8")
    sh = (root / "packaging" / "linux" / "baixar-modelos-ia.sh").read_text(encoding="utf-8")
    ps1 = (root / "packaging" / "build_release.ps1").read_text(encoding="utf-8")
    linux_build = (root / "packaging" / "linux" / "build_linux.sh").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    models_readme = (root / "models" / "README.md").read_text(encoding="utf-8")
    notices = (root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    help_modal = (root / "src" / "ui" / "components" / "help_modal.py").read_text(encoding="utf-8")

    expected_base = "Qwen3.5-4B-UD-Q4_K_XL.gguf"
    expected_mmproj = "Qwen3.5-4B-UD-Q4_K_XL-mmproj-BF16.gguf"
    expected_sha_base = "b252c5610a42ca82d20fe2a12813e9d069eed89292907e26c783eeb0bc961bc7"
    expected_sha_mmproj = "302b92d565080b9cc0281186979ae75a7429ec23d14f6f7607a035539b21f3a6"
    expected_repo = "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF"

    for content in (iss, sh, ps1, readme, models_readme, notices):
        assert expected_base in content
        assert expected_mmproj in content

    for content in (iss, sh):
        assert expected_sha_base in content
        assert expected_sha_mmproj in content
        assert expected_repo in content

    assert '[ValidateSet("NuExtract3", "Qwen3.5-4B")]' in ps1
    assert "Qwen3.5-4B" in changelog
    assert "Qwen3.5-4B" in linux_build
    assert "Qwen3.5-4B" in help_modal

    for content in (iss, sh, ps1, linux_build, readme, models_readme, notices, changelog, help_modal):
        lowered = content.lower()
        assert "qwen3-vl" not in lowered
        assert "noctrex" not in lowered
        assert "huihui" not in lowered
