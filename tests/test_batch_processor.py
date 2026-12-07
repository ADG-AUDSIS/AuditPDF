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
Testes unitários automatizados para o BatchProcessor e processamento em lote das 4 ferramentas.
Verifica ordenação natural, resolução de destinos e resiliência a erros.
"""
from pathlib import Path

import pymupdf as fitz

from src.core.batch_processor import BatchProcessor, natural_sort_key, scan_pdf_folder


def test_natural_sort_key():
    names = ["doc10.pdf", "doc2.pdf", "doc1.pdf", "doc20.pdf"]
    sorted_names = sorted(names, key=natural_sort_key)
    assert sorted_names == ["doc1.pdf", "doc2.pdf", "doc10.pdf", "doc20.pdf"]


def test_scan_pdf_folder_with_subfolders(tmp_path):
    # Cria estrutura com subpastas
    (tmp_path / "sub").mkdir()
    (tmp_path / "doc2.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "doc10.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "sub" / "doc1.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "ignorar.txt").write_text("texto")

    found = scan_pdf_folder(str(tmp_path), include_subfolders=True)
    names = [f.name for f in found]
    assert len(found) == 3
    assert "ignorar.txt" not in names


def test_resolve_output_filepath(tmp_path):
    p = tmp_path / "processo.pdf"
    custom_dir = tmp_path / "saida_lote"

    # 1. Mesma pasta
    out_ocr = BatchProcessor.resolve_output_filepath(p, "ocr", "same_folder")
    assert out_ocr == tmp_path / "processo_pesquisavel.pdf"

    out_ner = BatchProcessor.resolve_output_filepath(p, "auditner", "same_folder")
    assert out_ner == tmp_path / "processo_entidades_lgpd.xlsx"

    # 2. Pasta customizada
    out_custom = BatchProcessor.resolve_output_filepath(p, "ocr", "custom_folder", str(custom_dir))
    assert out_custom == custom_dir / "processo_pesquisavel.pdf"


def test_batch_process_single_file_password_resilience(tmp_path):
    # Arquivo com senha não deve travar o lote, mas retornar status PASSWORD
    protected_pdf = tmp_path / "protegido.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(str(protected_pdf), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="123", owner_pw="admin")
    doc.close()

    res = BatchProcessor.process_single_file(
        file_path=protected_pdf,
        tool_id="ocr",
        output_file=tmp_path / "out.pdf",
    )
    assert res["status"] == "PASSWORD"


def test_scan_pdf_folder_includes_images_and_ignores_hidden(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / ".audit_job").mkdir()
    (tmp_path / "doc2.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "foto1.png").write_bytes(b"png")
    (tmp_path / "sub" / "scan3.jpg").write_bytes(b"jpg")
    (tmp_path / "sub" / "doc4.webp").write_bytes(b"webp")
    (tmp_path / ".audit_job" / "partial.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "ignorar.txt").write_text("texto")

    found = scan_pdf_folder(str(tmp_path), include_subfolders=True)
    names = [f.name for f in found]
    assert names == ["doc2.pdf", "doc4.webp", "foto1.png", "scan3.jpg"]
    assert "ignorar.txt" not in names
    assert "partial.pdf" not in names


def test_batch_process_single_image_ocr_and_duration_format(tmp_path, monkeypatch):
    from PIL import Image, ImageDraw

    from src.utils.hasher import compute_file_sha256

    img_path = tmp_path / "comprovante.png"
    img = Image.new("RGB", (400, 200), "white")
    ImageDraw.Draw(img).text((20, 40), "CGM-Rio Lote", fill="black")
    img.save(img_path)
    orig_hash = compute_file_sha256(str(img_path))

    out_pdf = BatchProcessor.resolve_output_filepath(img_path, "ocr", "same_folder")
    assert out_pdf == tmp_path / "comprovante_pesquisavel.pdf"

    monkeypatch.setattr(
        "src.engines.ocr.pipeline.extract_tesseract_layout",
        lambda rgb, lang="por": [],
    )

    res = BatchProcessor.process_single_file(
        file_path=img_path,
        tool_id="ocr",
        output_file=out_pdf,
        options={"mode": "fast", "auto_deskew": False},
    )
    assert res["status"] == "OK"
    assert out_pdf.is_file()
    assert compute_file_sha256(str(img_path)) == orig_hash
    assert "ms" not in res["details"].lower()
    assert " s)" in res["details"] or " min" in res["details"]


def test_batch_process_auditner_exports_xlsx(tmp_path):
    """Valida a execução em lote do AuditNER com CPF e valor monetário gerando .xlsx."""
    import openpyxl

    pdf_path = tmp_path / "contrato_ner.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 80), "CPF do favorecido: 123.456.789-09")
    page.insert_text((50, 110), "Valor empenhado: R$ 1.250,00")
    doc.save(str(pdf_path))
    doc.close()

    out_xlsx = BatchProcessor.resolve_output_filepath(pdf_path, "auditner", "same_folder")
    assert out_xlsx == tmp_path / "contrato_ner_entidades_lgpd.xlsx"

    res = BatchProcessor.process_single_file(
        file_path=pdf_path,
        tool_id="auditner",
        output_file=out_xlsx,
        options={"ner_types": ["CPF", "VALOR"]},
    )
    assert res["status"] == "OK"
    assert out_xlsx.is_file()

    wb = openpyxl.load_workbook(str(out_xlsx))
    ws = wb.active
    classes = [ws.cell(row=r, column=2).value for r in range(2, ws.max_row + 1)]
    values = [ws.cell(row=r, column=3).value for r in range(2, ws.max_row + 1)]
    wb.close()

    assert "CPF" in classes
    assert "VALOR_BRL" in classes
    # Relatório LGPD mascara PII (CPF: ***.456.789-**) por padrão e preserva valores contábeis
    assert any("***.456.789-**" in str(v) for v in values)
    assert not any("123.456.789-09" in str(v) for v in values)
    assert any("1.250,00" in str(v) for v in values)


def test_batch_custom_folder_collision_and_local_ai_tool(tmp_path, monkeypatch):
    """Cobre desambiguação de colisões em custom_folder e execução em lote para local-ai."""
    root = tmp_path / "lote"
    sub_a = root / "sub_a"
    sub_b = root / "sub_b"
    out_dir = tmp_path / "saida_custom"
    sub_a.mkdir(parents=True)
    sub_b.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    f1 = sub_a / "processo.pdf"
    f2 = sub_b / "processo.pdf"

    d1 = fitz.open()
    p = d1.new_page(width=595, height=842)
    p.insert_text((60, 120), "Despacho administrativo CGM-Rio", fontsize=10)
    d1.save(str(f1))
    d1.save(str(f2))
    d1.close()

    # 1. Espelhamento de subpastas evita sobrescrita em custom_folder
    out1 = BatchProcessor.resolve_output_filepath(f1, "auditner", "custom_folder", custom_folder=str(out_dir), root_folder=str(root))
    out2 = BatchProcessor.resolve_output_filepath(f2, "auditner", "custom_folder", custom_folder=str(out_dir), root_folder=str(root))
    assert out1 != out2

    # 2. Execução em lote de local-ai
    def fake_transcribe_doc(**kw):
        text = "## Página 1\n\nTexto transcrito."
        out_p = kw.get("output_md_path")
        if out_p:
            Path(out_p).write_text(text, encoding="utf-8")
        return text

    monkeypatch.setattr(
        "src.engines.local_ai_engine.LocalAIEngine.transcribe_document",
        classmethod(lambda cls, **kw: fake_transcribe_doc(**kw)),
    )
    out_md = BatchProcessor.resolve_output_filepath(f1, "local-ai", "same_folder")
    res_ai = BatchProcessor.process_single_file(f1, "local-ai", out_md, options={"ai_engine": "local"})
    assert res_ai["status"] == "OK"
    assert out_md.is_file()
    assert "Texto transcrito." in out_md.read_text(encoding="utf-8")


def test_batch_process_local_ai_external_api_passes_lang_and_thinking(tmp_path, monkeypatch):
    """Garante que o lote de local-ai com API externa passa lang, thinking_mode e timeout_seconds."""
    pdf_path = tmp_path / "oficio_api.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 80), "Ofício administrativo")
    doc.save(str(pdf_path))
    doc.close()

    captured = {}

    class FakeProvider:
        def __init__(self, base_url=None, model=None, api_key="", provider_type="gemini", timeout_seconds=60, **_kw):
            captured["init"] = {
                "base_url": base_url,
                "model": model,
                "api_key": api_key,
                "provider_type": provider_type,
                "timeout_seconds": timeout_seconds,
            }

        def transcribe_page(self, image_bytes, rules_prompt="", thinking_mode=None, lang="por", **_kw):
            captured["call"] = {
                "image_len": len(image_bytes),
                "rules_prompt": rules_prompt,
                "thinking_mode": thinking_mode,
                "lang": lang,
            }
            return "Texto transcrito pela API externa."

    monkeypatch.setattr("src.config.settings.settings.strict_offline_lock", False)
    monkeypatch.setattr("src.engines.providers.api_provider.ExternalAPIProvider", FakeProvider)

    out_md = BatchProcessor.resolve_output_filepath(pdf_path, "local-ai", "same_folder")
    res = BatchProcessor.process_single_file(
        file_path=pdf_path,
        tool_id="local-ai",
        output_file=out_md,
        options={
            "ai_engine": "api",
            "api_provider": "gemini",
            "api_model": "gemini-2.5-flash",
            "api_key": "fake-key",
            "api_timeout_seconds": 45,
            "thinking_mode": False,
            "lang": "eng",
        },
    )
    assert res["status"] == "OK"
    assert captured["init"]["timeout_seconds"] == 45
    assert captured["call"]["lang"] == "eng"
    assert captured["call"]["thinking_mode"] is False
    assert "Texto transcrito pela API externa." in out_md.read_text(encoding="utf-8")
