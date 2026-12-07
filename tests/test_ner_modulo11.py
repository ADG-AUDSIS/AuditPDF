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
Testes unitários para o validador do algoritmo Módulo 11 da Receita Federal (AuditNER),
resolução de bounding boxes múltiplos, entidades LGPD e tarjamento digital.
Garante precisão matemática estrita (SAD v1.0 / RF08).
"""
import openpyxl
import pymupdf as fitz

from src.engines.audit_ner import AuditNER


class TestNERModulo11:
    """Validação matemática de CPFs e CNPJs."""

    def test_valid_cpfs(self):
        # CPFs matematicamente válidos conhecidos (Módulo 11)
        valid_cpfs = [
            "024.123.456-51",
            "111.444.777-35",
            "529.982.247-25",
            "123.456.789-09",
        ]
        for cpf in valid_cpfs:
            assert AuditNER.validate_cpf_modulo11(cpf) is True, f"CPF válido rejeitado: {cpf}"
        assert AuditNER.validate_cpf_modulo11(None) is False

    def test_invalid_cpfs(self):
        # CPFs com dígitos verificadores incorretos
        assert AuditNER.validate_cpf_modulo11("123.456.789-00") is False
        assert AuditNER.validate_cpf_modulo11("111.222.333-44") is False
        assert AuditNER.validate_cpf_modulo11("000.000.000-01") is False

    def test_homogeneous_cpfs_rejected(self):
        # Sequências repetidas são inválidas pela Receita Federal
        for i in range(10):
            fake = f"{i}" * 11
            assert AuditNER.validate_cpf_modulo11(fake) is False

    def test_valid_cnpjs(self):
        # CNPJ PCRJ/CGM: 42.498.600/0001-71
        # Cálculo: 424986000001 -> D1=7, D2=1
        assert AuditNER.validate_cnpj_modulo11("42.498.600/0001-71") is True
        # CNPJ Ministério da Fazenda: 00.394.460/0058-87
        assert AuditNER.validate_cnpj_modulo11("00.394.460/0058-87") is True

    def test_invalid_cnpjs(self):
        assert AuditNER.validate_cnpj_modulo11("42.498.600/0001-00") is False
        assert AuditNER.validate_cnpj_modulo11("11.111.111/1111-11") is False

    def test_duplicate_occurrences_get_distinct_bboxes_and_extended_patterns(self, tmp_path):
        """Ocorrências repetidas na mesma folha recebem bboxes distintas; suporta datas por extenso, R$ multilinha e SEI."""
        pdf_path = tmp_path / "ner_extended.pdf"
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 80), "Valor 1: R$  1.500,00 | CPF Simulado: 123.456.789-00")
        page.insert_text((50, 180), "Valor 2: R$  1.500,00 | Processo: 01/000.456/2026")
        page.insert_text((50, 240), "Rio de Janeiro, 15 de março de 2026")
        page.insert_text((50, 280), "Servidor: Maria Clara Silva | E-mail: maria@rio.rj.gov.br | Tel: (21) 99999-1234")
        doc.save(str(pdf_path))
        doc.close()

        allowed = {"CPF", "VALOR_BRL", "DATA", "PROCESSO_SEI", "EMAIL", "TELEFONE", "PESSOA_LGPD"}
        ents = AuditNER.scan_document(str(pdf_path), allowed_types=allowed, strict_mod11=False)

        valores = [e for e in ents if e.entity_type == "VALOR_BRL"]
        assert len(valores) == 2
        assert valores[0].bbox != valores[1].bbox
        assert valores[0].bbox[1] < valores[1].bbox[1]

        cpfs = [e for e in ents if e.entity_type == "CPF"]
        assert len(cpfs) == 1
        assert cpfs[0].is_valid_mod11 is False

        datas = [e for e in ents if e.entity_type == "DATA"]
        assert any("março" in d.raw_value.lower() for d in datas)
        assert any(e.entity_type == "PROCESSO_SEI" for e in ents)
        assert any(e.entity_type == "EMAIL" and e.normalized_value == "maria@rio.rj.gov.br" for e in ents)
        assert any(e.entity_type == "TELEFONE" for e in ents)
        assert any(e.entity_type == "PESSOA_LGPD" and "Maria Clara Silva" in e.normalized_value for e in ents)

        # Testa exportação Excel e tarjamento digital LGPD
        xlsx_out = tmp_path / "ner_out.xlsx"
        AuditNER.export_entities_to_excel(ents, str(xlsx_out))
        assert xlsx_out.is_file()
        wb = openpyxl.load_workbook(str(xlsx_out))
        assert wb.active.max_row >= len(ents) + 1
        wb.close()

        redacted_pdf = tmp_path / "redacted.pdf"
        AuditNER.apply_redactions_to_pdf(str(pdf_path), str(redacted_pdf), ents)
        assert redacted_pdf.is_file()
        with fitz.open(str(redacted_pdf)) as r_doc:
            r_text = r_doc[0].get_text()
            # CPF parcial (CGU/Transparência): 3 primeiros e 2 últimos dígitos ocultos; 6 centrais preservados
            assert "123.456.789-00" not in r_text
            assert "456.789" in r_text
            assert "maria@rio.rj.gov.br" not in r_text

    def test_glued_tokens_and_context_anchored_pessoa_lgpd(self, tmp_path):
        """Valida fallback para tokens colados (ex.: ':123.456.789-09') e ancora contextual de nomes LGPD."""
        pdf_path = tmp_path / "ner_glued_context.pdf"
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 80), "Interessado: João Pedro Almeida |CPF:123.456.789-09")
        page.insert_text((50, 120), "Auditor: João Pedro Almeida")
        doc.save(str(pdf_path))
        doc.close()

        ents = AuditNER.scan_document(
            str(pdf_path),
            allowed_types={"CPF", "PESSOA_LGPD"},
            strict_mod11=True,
        )
        cpfs = [e for e in ents if e.entity_type == "CPF"]
        pessoas = [e for e in ents if e.entity_type == "PESSOA_LGPD"]
        assert len(cpfs) == 1
        assert cpfs[0].bbox != (0.0, 0.0, 0.0, 0.0)
        assert len(pessoas) >= 2
        assert pessoas[0].bbox != pessoas[1].bbox

    def test_save_pages_metadata_and_ner_entities_executemany(self, tmp_path):
        """Valida gravação em lote via executemany de metadados de páginas e entidades ner_entities."""
        from src.db.connection import get_db_cursor
        from src.db.repository import create_session, save_ner_entities, save_pages_metadata
        from src.db.schema import initialize_database
        from src.engines.audit_ner import NEREntity

        initialize_database()
        sid = create_session(str(tmp_path / "lote.pdf"), "hash_ner_test", 2, 1024)
        save_pages_metadata(
            sid,
            [
                {"page_number": 1, "entities_count": 1},
                {"page_number": 2, "entities_count": 1},
            ],
        )
        ents = [
            NEREntity("CPF", "123.456.789-09", "123.456.789-09", True, 1, (10.0, 20.0, 90.0, 35.0)),
            NEREntity("VALOR_BRL", "R$ 500,00", "R$ 500,00", True, 2, (15.0, 40.0, 80.0, 55.0)),
        ]
        save_ner_entities(sid, ents)

        with get_db_cursor() as cur:
            cur.execute(
                "SELECT ne.entity_type, ne.raw_value, ne.normalized_value FROM ner_entities ne "
                "JOIN pages p ON p.id = ne.page_id WHERE p.session_id = ? ORDER BY p.page_number",
                (sid,),
            )
            rows = cur.fetchall()
        # PII é mascarado por padrão no SQLite (LGPD); CPF usa padrão ***.456.789-**
        assert [(r["entity_type"], r["normalized_value"]) for r in rows] == [
            ("CPF", "***.456.789-**"),
            ("VALOR_BRL", "R$ 500,00"),
        ]
        assert rows[0]["raw_value"] == "***.456.789-**"


def test_auditner_ocr_fallback_uses_settings_ocr_language_and_atomic_replace(tmp_path, monkeypatch):
    """AuditNER usa settings.ocr_language no OCR de fallback e replace_file_atomic no tarjamento."""
    import pymupdf as fitz

    from src.config.settings import settings
    from src.engines.audit_ner import AuditNER, NEREntity

    orig_lang = settings.ocr_language
    seen_langs = []

    def fake_extract(rgb, lang="por"):
        seen_langs.append(lang)
        return []

    monkeypatch.setattr("src.engines.ocr.tesseract_layout.extract_tesseract_layout", fake_extract)
    doc = fitz.open()
    page = doc.new_page(width=400, height=600)
    try:
        settings.ocr_language = "eng"
        AuditNER._extract_ocr_text_and_words(page, dpi=150)
        assert seen_langs == ["eng"]
    finally:
        settings.ocr_language = orig_lang
        doc.close()

    # Valida tarjamento usando replace_file_atomic sem arquivos temporários sobrando
    in_pdf = tmp_path / "ner_in.pdf"
    out_pdf = tmp_path / "ner_redacted.pdf"
    d2 = fitz.open()
    p2 = d2.new_page(width=400, height=600)
    p2.insert_text((40, 80), "CPF: 123.456.789-09")
    d2.save(str(in_pdf))
    d2.close()

    ent = NEREntity(
        entity_type="CPF",
        raw_value="123.456.789-09",
        normalized_value="12345678909",
        page_number=1,
        bbox=(40.0, 68.0, 180.0, 90.0),
        is_valid_mod11=True,
    )
    res_path = AuditNER.apply_redactions_to_pdf(str(in_pdf), str(out_pdf), [ent])
    assert res_path == str(out_pdf)
    assert out_pdf.is_file()
    assert not list(tmp_path.glob(".tmp_redact_*"))


def test_partial_cpf_redaction_native_formatted_and_unformatted(tmp_path):
    """Garante que o tarjamento parcial do CPF oculta os 3 primeiros e 2 últimos dígitos mantendo os 6 centrais."""
    in_pdf = tmp_path / "cpf_parcial_nativo.pdf"
    out_pdf = tmp_path / "cpf_parcial_out.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 100), "Titular A: 123.456.789-09")
    page.insert_text((50, 140), "Titular B: 98765432100")
    doc.save(str(in_pdf))
    doc.close()

    ents = AuditNER.scan_document(str(in_pdf), allowed_types={"CPF"}, strict_mod11=False)
    assert len(ents) == 2

    AuditNER.apply_redactions_to_pdf(str(in_pdf), str(out_pdf), ents, partial_cpf=True)
    with fitz.open(str(out_pdf)) as r_doc:
        txt = r_doc[0].get_text()
        assert "123.456.789-09" not in txt
        assert "98765432100" not in txt
        assert "456.789" in txt
        assert "654321" in txt


def test_tarja_manual_excel_and_pdf_redaction(tmp_path):
    """Tarja manual é aplicada no PDF e exportada no Excel como TARJA_MANUAL sem vazar PII bruto."""
    from src.engines.audit_ner import NEREntity

    in_pdf = tmp_path / "manual_in.pdf"
    out_pdf = tmp_path / "manual_out.pdf"
    out_xlsx = tmp_path / "manual_out.xlsx"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 100), "Dado confidencial secreto XYZ")
    page.insert_text((50, 140), "Texto público mantido")
    doc.save(str(in_pdf))
    doc.close()

    manual_ent = NEREntity(
        entity_type="TARJA_MANUAL",
        raw_value="Dado confidencial secreto XYZ",
        normalized_value="Região tarjada manualmente",
        is_valid_mod11=True,
        page_number=1,
        bbox=(45.0, 85.0, 260.0, 110.0),
        is_manual=True,
    )
    AuditNER.apply_redactions_to_pdf(
        str(in_pdf), str(out_pdf), [manual_ent], redact_types={"TARJA_MANUAL"}
    )
    with fitz.open(str(out_pdf)) as r_doc:
        txt = r_doc[0].get_text()
        assert "secreto XYZ" not in txt
        assert "Texto público mantido" in txt

    AuditNER.export_entities_to_excel([manual_ent], str(out_xlsx))
    wb = openpyxl.load_workbook(str(out_xlsx))
    ws = wb.active
    assert ws.cell(row=2, column=2).value == "TARJA_MANUAL"
    assert ws.cell(row=2, column=3).value == "Região tarjada manualmente"
    assert ws.cell(row=2, column=4).value == "Região tarjada manualmente"
    assert "secreto XYZ" not in str(ws.cell(row=2, column=3).value)
    wb.close()
