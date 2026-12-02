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
Teste de integração de ponta a ponta (E2E) de todo o pipeline do AuditPDF.
Escopo oficial: OCR Híbrido, Transcrição com IA e Rastreamento AuditNER & LGPD.
AuditPDF - CGM-Rio.
"""
from pathlib import Path

import openpyxl
import pymupdf as fitz
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QMessageBox

from src.core.checkpoint_manager import CheckpointManager
from src.core.job_controller import JobController, JobWorker
from src.core.thread_pool import CentralThreadPool
from src.db.repository import create_session, get_recent_audit_logs, record_audit_log
from src.engines.audit_ner import AuditNER
from src.engines.ocr_engine import OCREngine
from src.engines.pdf_structural import PDFStructuralEngine
from src.ui.components.progress_modal import ProgressModal
from src.ui.drawers.tool_options import NEROptionsWidget
from src.ui.main_window import MainWindow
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

        # Folha 2: Demonstrativo de Despesas com grade vetorial determinística (Lattice)
        p2 = doc.new_page(width=595, height=842)
        p2.insert_text((50, 70), "DEMONSTRATIVO DE LIQUIDAÇÃO DE DESPESA", fontsize=12)
        col_xs = [50, 110, 380, 520]
        row_ys = [90, 120, 150, 180]
        for x in col_xs:
            p2.draw_line((x, row_ys[0]), (x, row_ys[-1]), color=(0, 0, 0), width=1)
        for y in row_ys:
            p2.draw_line((col_xs[0], y), (col_xs[-1], y), color=(0, 0, 0), width=1)
        p2.insert_text((58, 110), "Item", fontsize=10)
        p2.insert_text((118, 110), "Descrição", fontsize=10)
        p2.insert_text((390, 110), "Valor", fontsize=10)
        p2.insert_text((58, 140), "01", fontsize=10)
        p2.insert_text((118, 140), "Consultoria em Governança", fontsize=10)
        p2.insert_text((390, 140), "R$ 45.200,00", fontsize=10)
        p2.insert_text((58, 170), "02", fontsize=10)
        p2.insert_text((118, 170), "Treinamento de Servidores", fontsize=10)
        p2.insert_text((390, 170), "R$ 18.500,50", fontsize=10)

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

        # 3. Renderização de Miniaturas e Página (APIs QImage thread-safe)
        img_thumb = PDFStructuralEngine.render_thumbnail_qimage(test_document, 1)
        assert img_thumb.width() > 0
        img_page = PDFStructuralEngine.render_page_qimage(test_document, 1, zoom=1.0)
        assert img_page.width() > 0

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

        # 5. Exportação do inventário AuditNER para Excel (com máscara LGPD)
        out_xlsx = str(tmp_path / "entidades_ner.xlsx")
        AuditNER.export_entities_to_excel(entities, out_xlsx)
        assert Path(out_xlsx).exists()
        wb = openpyxl.load_workbook(out_xlsx, data_only=False)
        assert len(wb.sheetnames) >= 1
        ws = wb.active
        assert ws.max_row >= 5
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
        assert any(log["action"] == "E2E_AUDIT_TEST" for log in logs)

    def test_bug1_job_controller_get_pool_and_thumbnails(self, qapp, test_document, monkeypatch):
        """Reproduz Bug 1: JobController não possui get_pool(), causando AttributeError ao carregar miniaturas."""
        win = MainWindow()
        try:
            # 1. JobController.get_pool() deve existir e retornar a instância singleton do QThreadPool
            pool = JobController.get_pool()
            assert pool is CentralThreadPool.get_instance()

            # 2. _load_grid_thumbnails_async deve agendar o worker sem levantar AttributeError
            win._load_grid_thumbnails_async(test_document, 2)
            assert win._thumb_worker is not None
        finally:
            JobController.shutdown(wait_ms=2000)
            win.close()

    def test_bug7_modal_worker_race_condition_fast_task(self, qapp, test_document, monkeypatch):
        """Reproduz Bug 7: Condição de corrida quando worker conclui antes de _bind_modal_worker conectar finished."""
        win = MainWindow()
        try:
            win.current_file_path = test_document
            win.current_page_count = 2
            win.current_file_hash = "abc123hash"

            # 1. Mock de tarefa ultrarrápida (geração de PDF pesquisável)
            monkeypatch.setattr(OCREngine, "generate_searchable_pdf", lambda **kw: kw.get("output_path", ""))

            # 2. Simula corrida determinística: worker conclui na pool antes de _bind_modal_worker ser chamado
            orig_submit_task = JobController.submit_task
            def deterministic_fast_submit(task_fn, *args, **kwargs):
                kwargs["start_immediately"] = True
                worker = orig_submit_task(task_fn, *args, **kwargs)
                CentralThreadPool.get_instance().waitForDone(1000)
                return worker

            monkeypatch.setattr(JobController, "submit_task", deterministic_fast_submit)

            # 3. Intercepta ProgressModal.exec com timer de segurança para evitar travamento infinito no pytest
            orig_modal_exec = ProgressModal.exec
            timed_out = False

            def safe_modal_exec(modal_self):
                nonlocal timed_out
                timer = QTimer(modal_self)
                timer.setSingleShot(True)

                def on_timeout():
                    nonlocal timed_out
                    timed_out = True
                    modal_self.reject()

                timer.timeout.connect(on_timeout)
                timer.start(2000)
                try:
                    return orig_modal_exec(modal_self)
                finally:
                    timer.stop()

            monkeypatch.setattr(ProgressModal, "exec", safe_modal_exec)

            # 4. Executa tarefa que utiliza ProgressModal e _bind_modal_worker (OCR modo rápido)
            win._run_ocr_task({"mode": "fast"})

            # 5. Validação: se o sinal finished foi perdido pela corrida, o modal travou e só saiu por timeout (reject)
            assert not timed_out, "Condição de corrida detectada: worker terminou antes de _bind_modal_worker e modal travou."
            assert win.active_progress_modal is not None
            assert win.active_progress_modal.result() == QDialog.Accepted, (
                f"Modal deveria ter sido aceito via callback de sucesso, mas obteve {win.active_progress_modal.result()}"
            )
        finally:
            JobController.shutdown(wait_ms=2000)
            win.close()

    def test_bug6_audit_ner_options_and_modulo11_filter(self, qapp, tmp_path, monkeypatch):
        """Reproduz Bug 6: AuditNER inclui entidades com Módulo 11 inválido e MainWindow._run_ner_task usa chaves incompatíveis."""
        # 1. Cria um PDF temporário contendo dados válidos e inválidos
        ner_doc = str(tmp_path / "ner_test.pdf")
        doc = fitz.open()
        p = doc.new_page(width=595, height=842)
        p.insert_text((50, 70), "CONTROLADORIA GERAL DO MUNICIPIO DO RIO DE JANEIRO", fontsize=12)
        p.insert_text((50, 100), "CPF Válido: 123.456.789-09", fontsize=10)
        p.insert_text((50, 120), "CPF Inválido: 123.456.789-00", fontsize=10)
        p.insert_text((50, 140), "CNPJ Válido: 42.498.600/0001-71", fontsize=10)
        p.insert_text((50, 160), "CNPJ Inválido: 42.498.600/0001-00", fontsize=10)
        p.insert_text((50, 180), "Valor: R$ 1.500,00", fontsize=10)
        p.insert_text((50, 200), "Data: 19/10/2026", fontsize=10)
        doc.save(ner_doc)
        doc.close()

        # 2. Verificação AuditNER.scan_document: apenas entidades com Módulo 11 válido devem ser retornadas
        ents = AuditNER.scan_document(ner_doc)
        assert all(e.is_valid_mod11 for e in ents), (
            f"AuditNER retornou entidades inválidas no Módulo 11: {[e.raw_value for e in ents if not e.is_valid_mod11]}"
        )
        assert [e.raw_value for e in ents if e.entity_type == "CPF"] == ["123.456.789-09"]
        assert [e.raw_value for e in ents if e.entity_type == "CNPJ"] == ["42.498.600/0001-71"]

        # 3. Instancia win = MainWindow()
        win = MainWindow()
        try:
            win.current_file_path = ner_doc
            win.current_page_count = 1
            win.current_file_hash = compute_file_sha256(ner_doc)

            # 4. Intercepta QMessageBox.information e warning, e _render_current_page
            info_calls = []
            warning_calls = []
            monkeypatch.setattr(QMessageBox, "information", lambda *args: info_calls.append(args))
            monkeypatch.setattr(QMessageBox, "warning", lambda *args: warning_calls.append(args))
            monkeypatch.setattr(win, "_render_current_page", lambda: None)

            # 5. Usa NEROptionsWidget, desmarca CPF e CNPJ, mantém VALOR e DATA
            widget = NEROptionsWidget()
            widget.chk_cpf.setChecked(False)
            widget.chk_cnpj.setChecked(False)
            assert widget.chk_valor.isChecked() is True
            assert widget.chk_data.isChecked() is True

            win._run_ner_task(widget.get_options())

            # 6. Verifica active_ner_types
            assert win.active_ner_types == {"VALOR_BRL", "DATA"}, (
                f"active_ner_types esperado {{'VALOR_BRL', 'DATA'}}, mas obteve {win.active_ner_types}"
            )

            # 7. Desmarca todas as 4 opções e chama _run_ner_task
            widget.chk_valor.setChecked(False)
            widget.chk_data.setChecked(False)
            win._run_ner_task(widget.get_options())

            assert len(warning_calls) > 0, (
                "QMessageBox.warning deveria ter sido chamado avisando para selecionar ao menos uma classe de entidade"
            )
        finally:
            JobController.shutdown(wait_ms=2000)
            win.close()

    def test_bug9_checkpoint_preserved_on_cancel(
        self, qapp, test_document, tmp_path, monkeypatch
    ):
        """Preservação de Checkpoint v2 incremental ao cancelar OCREngine.generate_searchable_pdf."""
        from src.utils.hasher import compute_file_sha256

        monkeypatch.setattr("src.engines.ocr_engine.CHECKPOINT_FREQUENCY", 1)
        jobs_dir = tmp_path / "jobs"
        monkeypatch.setattr("src.core.checkpoint_manager.JOBS_DIR", jobs_dir)

        doc_hash = compute_file_sha256(test_document)
        CheckpointManager.clear_job(doc_hash)

        worker1 = JobWorker(lambda w: None)
        worker1.signals.page_completed.connect(
            lambda page_num, status: worker1.cancel() if page_num == 1 else None
        )

        out_ocr = str(tmp_path / "ocr_cancel.pdf")
        OCREngine.generate_searchable_pdf(test_document, out_ocr, force_ocr=False, worker=worker1)

        assert worker1._finished_args is not None, "worker1._finished_args não deveria ser None"
        assert worker1._finished_args[0] is False, (
            f"generate_searchable_pdf deveria emitir success=False após cancelamento, mas emitiu: {worker1._finished_args}"
        )

        cp = CheckpointManager.find_resumable_job(test_document, doc_hash)
        assert cp is not None, "Checkpoint v2 foi indevidamente removido ao cancelar generate_searchable_pdf"
        assert cp["last_completed_page"] == 1, (
            f"last_completed_page deveria ser 1, mas foi {cp.get('last_completed_page')}"
        )
        CheckpointManager.clear_job(doc_hash)
