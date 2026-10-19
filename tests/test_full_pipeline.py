"""
Teste de integração de ponta a ponta (E2E) de todo o pipeline do AuditPDF.
AuditPDF - CGM-Rio.
"""
import os
import fitz
import openpyxl
import pytest
from pathlib import Path

from src.engines.pdf_structural import PDFStructuralEngine
from src.engines.ocr_engine import OCREngine
from src.engines.table_extractor import TableExtractor
from src.engines.excel_exporter import ExcelExporter
from src.engines.audit_ner import AuditNER
from src.core.checkpoint_manager import CheckpointManager
from src.db.repository import create_session, record_audit_log, get_recent_audit_logs
from src.utils.hasher import compute_file_sha256

class TestFullPipeline:
    """Verificação ponta a ponta de todas as camadas do sistema."""

    @pytest.fixture
    def test_document(self, tmp_path):
        """Gera um PDF representativo de autos do SEI com texto, dados de empenho e tabela."""
        doc_path = str(tmp_path / "processo_04_200_123_2026.pdf")
        doc = fitz.open()

        # Folha 1: Despacho com CPF e CNPJ
        p1 = doc.new_page(width=595, height=842)
        p1.insert_text((50, 70), "CONTROLADORIA GERAL DO MUNICÍPIO DO RIO DE JANEIRO", fontsize=12)
        p1.insert_text((50, 100), "PROCESSO ADMINISTRATIVO: 04/200.123/2026", fontsize=11)
        p1.insert_text((50, 140), "Contratante: CGM-Rio - CNPJ: 42.498.600/0001-71", fontsize=10)
        p1.insert_text((50, 160), "Auditor Responsável: CPF 123.456.789-09", fontsize=10)
        p1.insert_text((50, 180), "Data da Homologação: 09/10/2026", fontsize=10)
        p1.insert_text((50, 200), "Valor Total Empenhado: R$ 63.700,50", fontsize=10)

        # Folha 2: Demonstrativo de Despesas
        p2 = doc.new_page(width=595, height=842)
        p2.insert_text((50, 70), "DEMONSTRATIVO DE LIQUIDAÇÃO DE DESPESA", fontsize=12)
        p2.insert_text((50, 100), "Item | Descrição | Valor", fontsize=10)
        p2.insert_text((50, 120), "01 | Consultoria em Governança | R$ 45.200,00", fontsize=10)
        p2.insert_text((50, 140), "02 | Treinamento de Servidores | R$ 18.500,50", fontsize=10)

        doc.save(doc_path)
        doc.close()
        return doc_path

    def test_end_to_end_pipeline(self, test_document, tmp_path):
        # 1. Metadados e Hash
        info = PDFStructuralEngine.get_document_info(test_document)
        assert info["page_count"] == 2
        file_hash = compute_file_sha256(test_document)
        assert len(file_hash) == 64

        # 2. Sessão no SQLite
        sess_id = create_session(test_document, file_hash, 2, info["file_size_bytes"])
        assert sess_id > 0

        # 3. Renderização de Miniaturas e Página
        pix_thumb = PDFStructuralEngine.render_thumbnail(test_document, 1)
        assert pix_thumb.width() > 0
        pix_page = PDFStructuralEngine.render_page(test_document, 1, zoom=1.0)
        assert pix_page.width() > 0

        # 4. AuditNER e Validação Módulo 11
        entities = AuditNER.scan_document(test_document)
        assert len(entities) >= 4

        cpf_ent = next((e for e in entities if e.entity_type == "CPF"), None)
        assert cpf_ent is not None
        assert cpf_ent.is_valid_mod11 is True
        assert "123.456.789-09" in cpf_ent.raw_value

        cnpj_ent = next((e for e in entities if e.entity_type == "CNPJ"), None)
        assert cnpj_ent is not None
        assert cnpj_ent.is_valid_mod11 is True
        assert "42.498.600/0001-71" in cnpj_ent.raw_value

        # 5. Extração de Tabelas e Exportação para Excel
        out_xlsx = str(tmp_path / "empenho.xlsx")
        with fitz.open(test_document) as doc:
            grids = TableExtractor.detect_lattice_tables(doc[1], page_number=2)
            # Se detectou grade ou fallback
            if grids:
                ExcelExporter.export_grids_to_excel(grids, out_xlsx, add_total_sum_row=True)
                assert Path(out_xlsx).exists()
                wb = openpyxl.load_workbook(out_xlsx)
                assert len(wb.sheetnames) >= 1
                wb.close()

        # 6. Checkpoint Incremental
        CheckpointManager.save_checkpoint(
            job_id=sess_id,
            session_hash=file_hash,
            total_pages=2,
            last_completed_page=1,
            batch_size=50,
            output_partial_file=str(tmp_path / "part.pdf"),
        )
        loaded_cp = CheckpointManager.load_checkpoint()
        assert loaded_cp is not None
        assert loaded_cp["last_completed_page"] == 1
        CheckpointManager.clear_checkpoint()

        # 7. Trilha de Auditoria Imutável
        record_audit_log(
            action="E2E_AUDIT_TEST",
            file_name=Path(test_document).name,
            file_hash=file_hash,
            pages_affected=2,
            duration_ms=150,
            status="SUCCESS",
            details="Pipeline completo testado com sucesso."
        )
        logs = get_recent_audit_logs(limit=5)
        assert any(l["action"] == "E2E_AUDIT_TEST" for l in logs)
