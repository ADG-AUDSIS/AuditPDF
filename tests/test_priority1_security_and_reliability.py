"""
Testes de regressão dedicados para as correções da Prioridade 1 (Segurança, LGPD e Confiabilidade):
1. Tarjamento LGPD destrutivo em pixels raster (PDF_REDACT_IMAGE_PIXELS), redact_types e PDFs híbridos/tokens colados.
2. Proteção contra Excel Formula Injection (CWE-1236) e mascaramento LGPD padrão em Excel/SQLite.
3. Bloqueio de rede em strict_offline_lock, consentimento em probe/test_connection, validação de URL e leitura limitada.
4. Isolamento estrito de chaves de API por provedor (sem fallback cruzado nem escrita em get_options).
5. Proteção contra DoS em parse_page_selection() com intervalos enormes.
6. Preservação de transcrição VLM envolvida em cercas Markdown (guards.py / aligner.py / local_ai_engine.py).
7. Retomada de checkpoint OCR com múltiplas gravações subsequentes sem PermissionError no Windows.
8. Detecção do wheel local em iniciar_auditpdf.bat antes dos desvios goto.
"""
import io
import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pymupdf as fitz
import numpy as np
import openpyxl
import pytest
from PIL import Image

from src.config import secrets
from src.config.secrets import get_api_key, set_api_key
from src.config.settings import settings
from src.core.checkpoint_manager import CheckpointManager
from src.db.connection import get_db_cursor
from src.db.repository import create_session, save_ner_entities, save_pages_metadata
from src.db.schema import initialize_database
from src.engines.audit_ner import AuditNER, NEREntity
from src.engines.excel_exporter import ExcelExporter
from src.engines.local_ai_engine import strip_markdown_fences
from src.engines.ocr.aligner import tokenize_vlm_text
from src.engines.ocr.guards import evaluate_vlm_block_transcription
from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrWord
from src.engines.ocr.pipeline import HybridOcrPipeline, PageResult
from src.engines.providers.api_provider import (
    MAX_RESPONSE_BYTES,
    ExternalAPIProvider,
    validate_external_url,
)
from src.engines.table_extractor import TableCell, TableGrid
from src.ui.drawers.tool_options import AIOptionsWidget, OCROptionsWidget, parse_page_selection
from src.utils.formatters import mask_pii_value, sanitize_excel_text
from src.utils.hasher import compute_file_sha256


@pytest.fixture
def isolated_secrets(monkeypatch, tmp_path):
    fake_store = {}
    monkeypatch.setattr(secrets, "_IN_MEMORY_SECRETS", fake_store)
    monkeypatch.setattr(secrets, "_get_vault_file", lambda: tmp_path / ".vault.dat")

    fake_keyring = {}
    import sys

    mock_kr = MagicMock()
    mock_kr.set_password.side_effect = lambda svc, k, v: fake_keyring.__setitem__((svc, k), v)
    mock_kr.get_password.side_effect = lambda svc, k: fake_keyring.get((svc, k))
    mock_kr.delete_password.side_effect = lambda svc, k: fake_keyring.pop((svc, k), None)
    monkeypatch.setitem(sys.modules, "keyring", mock_kr)
    yield fake_keyring


def test_redaction_destroys_raster_image_pixels_permanently(tmp_path):
    """Garante que PDF_REDACT_IMAGE_PIXELS zera os pixels sob a tarja na imagem embutida."""
    img = Image.new("RGB", (400, 400), color=(220, 40, 40))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img_bytes = buf.getvalue()

    in_pdf = tmp_path / "scanned.pdf"
    out_pdf = tmp_path / "scanned_redacted.pdf"

    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    page.insert_image(fitz.Rect(0, 0, 400, 400), stream=img_bytes)
    doc.save(str(in_pdf))
    doc.close()

    ent = NEREntity(
        entity_type="CPF",
        raw_value="123.456.789-09",
        normalized_value="123.456.789-09",
        is_valid_mod11=True,
        page_number=1,
        bbox=(100.0, 100.0, 220.0, 160.0),
    )
    AuditNER.apply_redactions_to_pdf(str(in_pdf), str(out_pdf), [ent])

    with fitz.open(str(out_pdf)) as r_doc:
        imgs = r_doc[0].get_images(full=True)
        assert len(imgs) >= 1
        extracted = r_doc.extract_image(imgs[0][0])
        arr = np.array(Image.open(io.BytesIO(extracted["image"])).convert("RGB"))
        # Região central tarjada (y=115..145, x=115..205) deve ter seus pixels originais (220,40,40)
        # destruídos permanentemente (PyMuPDF limpa os pixels para branco/preto uniforme na imagem embutida)
        redacted_patch = arr[115:145, 115:205]
        assert redacted_patch.min() >= 250 or redacted_patch.max() <= 5
        # Região fora da tarja deve permanecer intacta (vermelho original)
        untouched_pixel = arr[20, 20]
        assert int(untouched_pixel[0]) >= 200 and int(untouched_pixel[1]) <= 60


def test_redaction_respects_custom_and_empty_redact_types(tmp_path):
    """Garante que redact_types permite tarjar VALOR_BRL/PROCESSO_SEI e respeita conjunto vazio."""
    in_pdf = tmp_path / "custom_types.pdf"
    doc = fitz.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((50, 80), "Processo: 01/000.456/2026 | Valor: R$ 9.876,54")
    doc.save(str(in_pdf))
    doc.close()

    ents = AuditNER.scan_document(str(in_pdf), allowed_types={"VALOR_BRL", "PROCESSO_SEI"})
    assert len(ents) == 2

    out_valor = tmp_path / "redacted_valor.pdf"
    AuditNER.apply_redactions_to_pdf(str(in_pdf), str(out_valor), ents, redact_types={"VALOR_BRL"})
    with fitz.open(str(out_valor)) as d:
        txt = d[0].get_text()
        assert "9.876,54" not in txt
        assert "01/000.456/2026" in txt

    out_none = tmp_path / "redacted_none.pdf"
    AuditNER.apply_redactions_to_pdf(str(in_pdf), str(out_none), ents, redact_types=set())
    with fitz.open(str(out_none)) as d:
        txt = d[0].get_text()
        assert "9.876,54" in txt
        assert "01/000.456/2026" in txt


def test_auditner_glued_prefix_tokens_and_hybrid_page_ocr(tmp_path, monkeypatch):
    """Valida resolução de bbox para tokens com prefixo colado e OCR complementar em página híbrida."""
    pdf_path = tmp_path / "hybrid_sei.pdf"
    img = Image.new("RGB", (400, 500), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    # Cabeçalho nativo SEI-Rio (> 15 chars) + imagem escaneada dominante (> 25% da área)
    page.insert_text((40, 40), "PREFEITURA DA CIDADE DO RIO DE JANEIRO - SEI-RIO")
    page.insert_image(fitz.Rect(40, 100, 540, 750), stream=buf.getvalue())
    doc.save(str(pdf_path))
    doc.close()

    # Simula OCR complementar retornando tokens com prefixo colado ('CPF:123.456.' + '789-09')
    fake_ocr_words = [
        (100.0, 200.0, 190.0, 215.0, "CPF:123.456."),
        (192.0, 200.0, 240.0, 215.0, "789-09"),
        (100.0, 230.0, 160.0, 245.0, "Tel:(21)"),
        (165.0, 230.0, 240.0, 245.0, "99888-7766"),
    ]
    fake_ocr_text = "CPF:123.456. 789-09\nTel:(21) 99888-7766"

    monkeypatch.setattr(
        AuditNER,
        "_extract_ocr_text_and_words",
        staticmethod(lambda pg, dpi=200: (fake_ocr_text, fake_ocr_words)),
    )

    ents = AuditNER.scan_document(
        str(pdf_path),
        allowed_types={"CPF", "TELEFONE"},
        strict_mod11=True,
        use_ocr_fallback=True,
    )
    cpfs = [e for e in ents if e.entity_type == "CPF"]
    tels = [e for e in ents if e.entity_type == "TELEFONE"]
    assert len(cpfs) == 1
    assert cpfs[0].bbox == (100.0, 200.0, 240.0, 215.0)
    assert len(tels) == 1
    assert tels[0].bbox == (100.0, 230.0, 240.0, 245.0)


def test_excel_formula_injection_and_lgpd_masking(tmp_path):
    """Valida sanitização CWE-1236 em ExcelExporter/AuditNER preservando float e =SUM(), além de máscara LGPD."""
    assert sanitize_excel_text("=CMD|' /C calc'!A0").startswith("'")
    assert sanitize_excel_text("+1+1").startswith("'")
    assert sanitize_excel_text("-2+3").startswith("'")
    assert sanitize_excel_text("@SUM(1,2)").startswith("'")
    assert sanitize_excel_text("\t=1+1").startswith("'")
    assert sanitize_excel_text("  =HYPERLINK(\"http://x\")").startswith("'")
    assert sanitize_excel_text("Secretaria Municipal") == "Secretaria Municipal"

    grid = TableGrid(
        page_number=1,
        table_index=0,
        bbox=(0, 0, 100, 100),
        row_count=3,
        col_count=2,
        cells=[
            TableCell(row_idx=0, col_idx=0, raw_text="=1+1Header"),
            TableCell(row_idx=0, col_idx=1, raw_text="Valor"),
            TableCell(row_idx=1, col_idx=0, raw_text="+cmd|' /C calc'!A0"),
            TableCell(row_idx=1, col_idx=1, raw_text="R$ 1.500,50", numeric_value=1500.50),
            TableCell(row_idx=2, col_idx=0, raw_text="@SUM(B2:B2)"),
            TableCell(row_idx=2, col_idx=1, raw_text="R$ 500,00", numeric_value=500.00),
        ],
    )
    xlsx_tables = tmp_path / "tables_safe.xlsx"
    ExcelExporter.export_grids_to_excel([grid], str(xlsx_tables), add_total_sum_row=True)

    wb = openpyxl.load_workbook(str(xlsx_tables))
    ws = wb.active
    assert ws.cell(1, 1).value == "'=1+1Header"
    assert ws.cell(2, 1).value == "'+cmd|' /C calc'!A0"
    assert ws.cell(3, 1).value == "'@SUM(B2:B2)"
    # Valores numéricos permanecem float puro e linha TOTAL mantém fórmula =SUM()
    assert isinstance(ws.cell(2, 2).value, float)
    assert ws.cell(2, 2).value == pytest.approx(1500.50)
    assert ws.cell(4, 2).value == "=SUM(B2:B3)"
    wb.close()

    # AuditNER Excel: PII mascarado por padrão e fórmulas sanitizadas
    ents = [
        NEREntity("CPF", "123.456.789-09", "123.456.789-09", True, 1, (10, 10, 80, 25)),
        NEREntity("EMAIL", "maria@rio.rj.gov.br", "maria@rio.rj.gov.br", True, 1, (10, 30, 120, 45)),
        NEREntity("PESSOA_LGPD", "=Maria Silva", "=Maria Silva", True, 1, (10, 50, 120, 65)),
        NEREntity("VALOR_BRL", "R$ 2.000,00", "R$ 2.000,00", True, 1, (10, 70, 90, 85)),
    ]
    xlsx_ner = tmp_path / "ner_lgpd.xlsx"
    AuditNER.export_entities_to_excel(ents, str(xlsx_ner))
    wb2 = openpyxl.load_workbook(str(xlsx_ner))
    ws2 = wb2.active
    # CPF e Email não podem aparecer em texto claro em nenhuma célula
    all_vals = [str(ws2.cell(r, c).value or "") for r in range(2, 6) for c in range(1, 7)]
    joined = "\n".join(all_vals)
    assert "123.456.789-09" not in joined
    assert "maria@rio.rj.gov.br" not in joined
    assert "123.***.***-09" in joined
    assert "m***@rio.rj.gov.br" in joined
    assert "R$ 2.000,00" in joined
    # Valor com '=' no nome mascarado também sanitizado
    assert ws2.cell(4, 3).value.startswith("'=")
    wb2.close()

    # SQLite: save_ner_entities mascara PII por padrão
    initialize_database()
    sid = create_session(str(tmp_path / "lgpd_db.pdf"), "hash_lgpd_db", 1, 512)
    save_pages_metadata(sid, [{"page_number": 1}])
    save_ner_entities(sid, ents)
    with get_db_cursor() as cur:
        cur.execute(
            "SELECT entity_type, raw_value, normalized_value FROM ner_entities "
            "WHERE page_id IN (SELECT id FROM pages WHERE session_id = ?)",
            (sid,),
        )
        db_rows = {r["entity_type"]: (r["raw_value"], r["normalized_value"]) for r in cur.fetchall()}
    assert db_rows["CPF"] == ("123.***.***-09", "123.***.***-09")
    assert db_rows["EMAIL"] == ("m***@rio.rj.gov.br", "m***@rio.rj.gov.br")
    assert db_rows["VALOR_BRL"] == ("R$ 2.000,00", "R$ 2.000,00")


def test_external_api_provider_offline_lock_url_validation_and_bounded_read(monkeypatch):
    """Garante bloqueio offline, rejeição de URLs inseguras (file://, HTTP remoto) e limite de leitura."""
    # 1. Validação de URL
    with pytest.raises(ValueError):
        validate_external_url("file:///C:/Windows/win.ini")
    with pytest.raises(ValueError):
        validate_external_url("ftp://example.com/models")
    with pytest.raises(ValueError):
        validate_external_url("http://api.openai.com/v1")
    assert validate_external_url("https://api.openai.com/v1/") == "https://api.openai.com/v1"
    assert validate_external_url("http://localhost:11434/v1/") == "http://localhost:11434/v1"
    assert validate_external_url("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434/v1"

    # 2. strict_offline_lock=True bloqueia qualquer abertura de socket
    monkeypatch.setattr(settings, "strict_offline_lock", True)
    prov = ExternalAPIProvider(api_key="test-key", provider_type="gemini")
    with patch("urllib.request.urlopen") as mock_open:
        with pytest.raises(PermissionError):
            prov.list_available_models()
        with pytest.raises(PermissionError):
            prov.auto_detect_model(force=True, probe=True)
        with pytest.raises(PermissionError):
            prov.probe_model("gemini-2.5-flash")
        with pytest.raises(PermissionError):
            prov.transcribe_page(b"png-bytes")
        ok, msg = prov.test_connection()
        assert ok is False
        assert "Offline" in msg
        mock_open.assert_not_called()

    # 3. Resposta acima de MAX_RESPONSE_BYTES falha com ValueError (anti-OOM)
    monkeypatch.setattr(settings, "strict_offline_lock", False)
    oversized_resp = MagicMock()
    oversized_resp.status = 200
    oversized_resp.read.return_value = b"x" * (MAX_RESPONSE_BYTES + 1)
    oversized_resp.__enter__.return_value = oversized_resp
    with patch("urllib.request.urlopen", return_value=oversized_resp):
        with pytest.raises(ValueError, match="excedeu o limite"):
            prov.list_available_models()


def test_cross_provider_key_isolation_and_consent_enforcement(qapp, isolated_secrets, monkeypatch):
    """Garante isolamento de chaves entre provedores, sem escrita em get_options() e revogação de consentimento."""
    from PySide6.QtWidgets import QMessageBox
    from src.ui.components import external_ai_consent
    from src.ui.components.settings_workspace import SettingsWorkspace

    initialize_database()
    monkeypatch.setattr(settings, "strict_offline_lock", False)
    monkeypatch.setattr(settings, "ai_engine_type", "api")

    # Grava chave padrão e chave Gemini, mas nenhuma chave para custom/openai
    set_api_key("legacy-default-secret")
    set_api_key("gemini-only-secret", "api_key_gemini")
    assert get_api_key("api_key_gemini") == "gemini-only-secret"
    assert get_api_key("api_key_custom") is None
    assert get_api_key("api_key_openai") is None

    # Trocar provedor em OCROptionsWidget e AIOptionsWidget não vaza chave nem grava em get_options()
    ocr_w = OCROptionsWidget()
    ocr_w.rb_ocr_engine_api.setChecked(True)
    idx_custom = ocr_w.combo_ocr_provider.findData("custom")
    ocr_w.combo_ocr_provider.setCurrentIndex(idx_custom)
    assert ocr_w.txt_ocr_api_key.text() == ""
    ocr_w.txt_ocr_api_key.setText("unsaved-temp-key")
    opts = ocr_w.get_options()
    assert opts["api_key"] == "unsaved-temp-key"
    assert get_api_key("api_key_custom") is None  # get_options() não escreve no keyring

    ai_w = AIOptionsWidget()
    ai_w.rb_engine_api.setChecked(True)
    idx_oai = ai_w.combo_tool_provider.findData("openai")
    ai_w.combo_tool_provider.setCurrentIndex(idx_oai)
    assert ai_w.txt_tool_api_key.text() == ""
    ai_w.txt_tool_api_key.setText("unsaved-openai-key")
    assert ai_w.get_options()["api_key"] == "unsaved-openai-key"
    assert get_api_key("api_key_openai") is None

    # Reativar chk_offline_lock limpa _SESSION_CONSENTED_TARGETS e bloqueia detect/test
    ws = SettingsWorkspace()
    try:
        external_ai_consent._SESSION_CONSENTED_TARGETS.add("https://generativelanguage.googleapis.com")
        ws.chk_offline_lock.setChecked(True)
        assert len(external_ai_consent._SESSION_CONSENTED_TARGETS) == 0

        with patch("urllib.request.urlopen") as mock_open, patch.object(QMessageBox, "warning"):
            ws.txt_api_key.setText("gemini-only-secret")
            ws._detect_api_models()
            ws._test_api_connection()
            mock_open.assert_not_called()

        # Mesmo desbloqueado, rejeitar o consentimento impede chamada externa
        ws.chk_offline_lock.setChecked(False)
        with patch.object(
            external_ai_consent.ExternalAIConsentModal,
            "request_consent_if_needed",
            return_value=False,
        ), patch("urllib.request.urlopen") as mock_open:
            ws._detect_api_models()
            ws._test_api_connection()
            mock_open.assert_not_called()
    finally:
        ws.close()
        ocr_w.close()
        ai_w.close()


def test_parse_page_selection_huge_range_fast_and_clamped():
    """Intervalos absurdos como 1-999999999 não travam a UI e são limitados a total_pages."""
    t0 = time.perf_counter()
    pages = parse_page_selection("1-999999999", total_pages=10, page_scope="custom")
    elapsed = time.perf_counter() - t0
    assert pages == list(range(1, 11))
    assert elapsed < 0.1

    assert parse_page_selection("999999-999999999", total_pages=10, page_scope="custom") == []


def test_markdown_fences_preserve_vlm_transcription():
    """Cercas Markdown envolvendo transcrições VLM são removidas preservando integralmente o texto."""
    w1 = OcrWord(text="Pr0cess0", bbox=BBox(0, 0, 50, 20), confidence=70.0)
    w2 = OcrWord(text="Adm1n1strat1v0", bbox=BBox(55, 0, 150, 20), confidence=70.0)
    blk = OcrBlock(block_id=1, lines=[OcrLine(words=[w1, w2], bbox=BBox(0, 0, 150, 20))], bbox=BBox(0, 0, 150, 20))

    fenced = "```markdown\nProcesso Administrativo\n```"
    res = evaluate_vlm_block_transcription(blk, fenced)
    assert res.accepted is True
    assert res.final_text == "Processo Administrativo"

    assert tokenize_vlm_text("```text\nDespacho do Prefeito\nRio de Janeiro\n```") == [
        "Despacho", "do", "Prefeito", "Rio", "de", "Janeiro"
    ]
    assert tokenize_vlm_text("Despacho ```bloco``` Rio") == ["Despacho", "Rio"]
    assert strip_markdown_fences("```markdown\nLinha 1\nLinha 2\n```") == "Linha 1\nLinha 2"
    assert strip_markdown_fences("Texto sem abertura```") == "Texto sem abertura"


def test_checkpoint_resume_subsequent_saves_without_windows_lock_error(tmp_path, monkeypatch):
    """
    Retoma um job com partial.pdf existente e força múltiplos checkpoints subsequentes
    (checkpoint_frequency=1), validando que partial.pdf não fica travado (PermissionError no Windows).
    """
    in_pdf = tmp_path / "proc_5p.pdf"
    out_pdf = tmp_path / "proc_5p_ocr.pdf"
    doc = fitz.open()
    for i in range(1, 6):
        p = doc.new_page(width=595, height=842)
        p.insert_text((50, 100), f"Pagina original {i}")
    doc.save(str(in_pdf))
    doc.close()

    doc_hash = compute_file_sha256(str(in_pdf))
    CheckpointManager.clear_job(doc_hash)

    def fake_process_single_page(self, page, page_number, active_vlm, rules_prompt, worker=None):
        w = OcrWord(text=f"OCR{page_number}", bbox=BBox(10, 10, 80, 30), confidence=95.0)
        blk = OcrBlock(block_id=1, lines=[OcrLine(words=[w], bbox=w.bbox)], bbox=w.bbox)
        return PageResult(
            page_number=page_number,
            skipped_existing_text=False,
            is_blank=False,
            blocks=[blk],
            markdown_text=f"Texto {page_number}",
        )

    monkeypatch.setattr(HybridOcrPipeline, "process_single_page", fake_process_single_page)

    class StopAtPageWorker:
        def __init__(self, stop_at: int):
            self.stop_at = stop_at
            self.is_cancelled = False

        def check_pause(self):
            pass

        def emit_progress(self, current, total, message):
            if current >= self.stop_at:
                self.is_cancelled = True

        def emit_finished(self, ok, msg):
            pass

    # Execução 1: conclui página 1 e salva partial.pdf
    p1 = HybridOcrPipeline(mode="fast", auto_deskew=False)
    assert p1.run(str(in_pdf), str(out_pdf), worker=StopAtPageWorker(1), checkpoint_frequency=1) == ""
    state1 = CheckpointManager.find_resumable_job(str(in_pdf), doc_hash)
    assert state1 is not None and state1["completed_pages"] == [1]

    # Execução 2: retoma, conclui páginas 2 e 3 gravando novos checkpoints em partial.pdf sem PermissionError
    p2 = HybridOcrPipeline(mode="fast", auto_deskew=False)
    assert p2.run(str(in_pdf), str(out_pdf), worker=StopAtPageWorker(3), resume_state=state1, checkpoint_frequency=1) == ""
    state2 = CheckpointManager.find_resumable_job(str(in_pdf), doc_hash)
    assert state2 is not None and state2["completed_pages"] == [1, 2, 3]
    partial_path = Path(state2["partial_pdf_path"])
    assert partial_path.is_file()
    with fitz.open(str(partial_path)) as partial_doc:
        assert len(partial_doc) == 3

    # Execução 3: conclui até a página 5
    p3 = HybridOcrPipeline(mode="fast", auto_deskew=False)
    final_out = p3.run(str(in_pdf), str(out_pdf), resume_state=state2, checkpoint_frequency=1)
    assert Path(final_out).is_file()
    with fitz.open(final_out) as fdoc:
        assert len(fdoc) == 5


def test_iniciar_auditpdf_bat_discovers_local_wheel_before_gotos():
    """Garante que iniciar_auditpdf.bat detecta LOCAL_LLAMA_WHL antes dos saltos --reinstall/--gpu/--vulkan."""
    bat_path = Path(__file__).resolve().parent.parent / "iniciar_auditpdf.bat"
    content = bat_path.read_text(encoding="utf-8", errors="replace")
    pos_wheel = content.find('set "LOCAL_LLAMA_WHL="')
    pos_reinstall = content.find('if /i "%ARG1%"=="--reinstall" goto DO_INSTALL')
    pos_gpu = content.find('if /i "%ARG1%"=="--gpu" goto INSTALL_LLAMA_ONLY')
    assert pos_wheel != -1
    assert pos_reinstall != -1
    assert pos_gpu != -1
    assert pos_wheel < pos_reinstall
    assert pos_wheel < pos_gpu
