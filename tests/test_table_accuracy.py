"""
Testes de acurácia numérica e calculabilidade no Microsoft Excel (=SOMA()).
Garante conformidade com SAD v1.0 / RF02 / RNF02.
"""
import pymupdf as fitz
import pytest
import openpyxl
from pathlib import Path

from src.utils.formatters import parse_brazilian_currency_to_float
from src.engines.table_extractor import TableExtractor, TableGrid, TableCell
from src.engines.excel_exporter import ExcelExporter

class TestTableAccuracy:
    """Verifica conversão de valores contábeis e integridade de planilhas."""

    def test_brazilian_currency_parser(self):
        # Valores monetários padrão
        assert parse_brazilian_currency_to_float("R$ 1.234,56") == 1234.56
        assert parse_brazilian_currency_to_float("R$ 45.200,00") == 45200.00
        assert parse_brazilian_currency_to_float("18.500,50") == 18500.50
        assert parse_brazilian_currency_to_float("R$ 0,00") == 0.0

        # Notação contábil de parênteses para negativo
        assert parse_brazilian_currency_to_float("(500,00)") == -500.00
        assert parse_brazilian_currency_to_float("(R$ 1.200,50)") == -1200.50
        assert parse_brazilian_currency_to_float("- R$ 350,20") == -350.20

        # Casos de borda com múltiplos separadores ou ausência de dígitos
        assert parse_brazilian_currency_to_float("1.234.56") == 1234.56
        assert parse_brazilian_currency_to_float("1.234.567") == 1234567.0
        assert parse_brazilian_currency_to_float("1,234,56") == 1234.56
        assert parse_brazilian_currency_to_float("1,234.56") == 1234.56
        assert parse_brazilian_currency_to_float(".") is None
        assert parse_brazilian_currency_to_float(",") is None

        # Texto não numérico deve retornar None
        assert parse_brazilian_currency_to_float("Licença de Software") is None
        assert parse_brazilian_currency_to_float("Fls. 14") is None

    def test_excel_export_float_types(self, tmp_path):
        out_file = str(tmp_path / "test_demonstrativo.xlsx")

        # Cria grade simulada com 1 cabeçalho e 2 linhas de dados
        cells = [
            # Linha 0 (Cabeçalho)
            TableCell(row_idx=0, col_idx=0, raw_text="Item"),
            TableCell(row_idx=0, col_idx=1, raw_text="Descrição"),
            TableCell(row_idx=0, col_idx=2, raw_text="Total (R$)"),

            # Linha 1 (Dados)
            TableCell(row_idx=1, col_idx=0, raw_text="01"),
            TableCell(row_idx=1, col_idx=1, raw_text="Serviço de Auditoria"),
            TableCell(row_idx=1, col_idx=2, raw_text="45.200,00", numeric_value=45200.00),

            # Linha 2 (Dados)
            TableCell(row_idx=2, col_idx=0, raw_text="02"),
            TableCell(row_idx=2, col_idx=1, raw_text="Suporte em TI"),
            TableCell(row_idx=2, col_idx=2, raw_text="18.500,50", numeric_value=18500.50),
        ]

        grid = TableGrid(
            table_index=1,
            page_number=1,
            row_count=3,
            col_count=3,
            cells=cells
        )

        ExcelExporter.export_grids_to_excel([grid], out_file, add_total_sum_row=True)

        # Valida o arquivo gerado via openpyxl
        wb = openpyxl.load_workbook(out_file, data_only=False)
        ws = wb.active

        # Valida tipos de dados nativos
        val1 = ws.cell(row=2, column=3).value
        val2 = ws.cell(row=3, column=3).value

        assert isinstance(val1, (float, int))
        assert val1 == 45200.00
        assert isinstance(val2, (float, int))
        assert val2 == 18500.50

        # Valida a presença da fórmula de soma
        formula_cell = ws.cell(row=4, column=3).value
        assert formula_cell == "=SUM(C2:C3)"

        wb.close()

    def test_simulated_prose_document_returns_no_tables(self):
        """Documento simulado com texto corrido e moldura/linhas não deve ser despejado como tabela Excel."""
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.draw_rect((30, 30, 565, 810))
        page.draw_line((40, 80), (555, 80))
        page.insert_text((50, 60), "PREFEITURA DA CIDADE DO RIO DE JANEIRO - CGM-RIO")
        page.insert_text(
            (50, 120),
            "Relatorio simulado de auditoria administrativa sem nenhuma tabela formatada.",
        )
        page.insert_text(
            (50, 145),
            "O processo 01/000.123/2026 foi analisado com parecer favoravel em 15 de marco de 2026.",
        )
        page.insert_text((50, 170), "Valor total apurado: R$ 1.250,00 referente a contrato vigente.")

        lattice_grids = TableExtractor.extract_tables(page, page_number=1, method="lattice")
        stream_grids = TableExtractor.extract_tables(page, page_number=1, method="stream")
        doc.close()

        assert lattice_grids == []
        assert stream_grids == []

    def test_bordered_table_with_merged_header_and_multiple_tables(self, tmp_path):
        """Extrai múltiplas tabelas na mesma folha preservando colspan e valores float calculáveis."""
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)

        # Tabela 1: cabeçalho mesclado (colspan=2)
        page.draw_rect((50, 50, 420, 190))
        page.draw_line((50, 95), (420, 95))
        page.draw_line((50, 140), (420, 140))
        page.draw_line((180, 95), (180, 190))
        page.draw_line((300, 50), (300, 190))
        page.insert_text((90, 78), "Demonstrativo Geral")
        page.insert_text((320, 78), "Valor")
        page.insert_text((60, 122), "Item 01")
        page.insert_text((190, 122), "Auditoria")
        page.insert_text((310, 122), "R$ 1.200,50")
        page.insert_text((60, 168), "Item 02")
        page.insert_text((190, 168), "Consultoria")
        page.insert_text((310, 168), "R$ 800,00")

        # Tabela 2 na mesma folha
        page.draw_rect((50, 300, 420, 420))
        page.draw_line((50, 360), (420, 360))
        page.draw_line((230, 300), (230, 420))
        page.insert_text((60, 335), "Unidade")
        page.insert_text((250, 335), "Saldo")
        page.insert_text((60, 395), "SUBAC")
        page.insert_text((250, 395), "R$ 500,00")

        grids = TableExtractor.extract_tables(page, page_number=1, method="lattice")
        doc.close()

        assert len(grids) == 2
        merged_cells = [c for c in grids[0].cells if c.colspan > 1]
        assert len(merged_cells) >= 1
        assert any(c.numeric_value == 1200.50 for c in grids[0].cells)
        assert any(c.numeric_value == 500.00 for c in grids[1].cells)

        out_xlsx = str(tmp_path / "multi_tables.xlsx")
        ExcelExporter.export_grids_to_excel(grids, out_xlsx, add_total_sum_row=True)
        wb = openpyxl.load_workbook(out_xlsx)
        assert len(wb.sheetnames) == 2
        assert len(wb.worksheets[0].merged_cells.ranges) >= 1
        wb.close()

    @staticmethod
    def _rasterize_doc_to_image_pdf(src_doc: fitz.Document, dpi: int = 200) -> fitz.Document:
        """Converte documento vetorial em PDF puramente rasterizado (sem camada de texto)."""
        raster_doc = fitz.open()
        for src_page in src_doc:
            pix = src_page.get_pixmap(dpi=dpi, alpha=False)
            img_page = raster_doc.new_page(width=src_page.rect.width, height=src_page.rect.height)
            img_page.insert_image(img_page.rect, stream=pix.tobytes("png"))
        return raster_doc

    def test_rasterized_lattice_table_with_tinted_background_and_merged_rows(self, tmp_path):
        """Extrai tabela rasterizada com fundo colorido, células curtas e spans no modo Lattice."""
        vec_doc = fitz.open()
        page = vec_doc.new_page(width=595, height=842)
        # Fundo creme uniforme em toda a folha (cenário que quebrava com C=-2)
        page.draw_rect(page.rect, color=None, fill=(0.98, 0.97, 0.94))

        # Cabeçalho + moldura simples acima (não deve gerar falso positivo)
        page.draw_rect((40, 40, 555, 110), color=(0.3, 0.3, 0.3), width=1.0)
        page.insert_text((55, 70), "PROCESSO ADMINISTRATIVO SIMULADO", fontsize=11)
        page.insert_text((55, 92), "UNIDADE DE AUDITORIA INTERNA", fontsize=10)

        # Tabela com bordas, sombreamento alternado e linha de total mesclada
        x0, y0, x1, y1 = 50, 180, 545, 360
        page.draw_rect((x0, y0, 545, 225), color=None, fill=(0.90, 0.93, 0.98))
        page.draw_rect((x0, 270, 545, 315), color=None, fill=(0.99, 0.97, 0.85))
        page.draw_rect((x0, y0, x1, y1), color=(0.2, 0.2, 0.2), width=1.2)
        for yy in (225, 270, 315):
            page.draw_line((x0, yy), (x1, yy), color=(0.2, 0.2, 0.2), width=1.0)
        for xx in (110, 340, 440):
            page.draw_line((xx, y0), (xx, 315), color=(0.2, 0.2, 0.2), width=1.0)
        page.draw_line((440, 315), (440, y1), color=(0.2, 0.2, 0.2), width=1.0)

        page.insert_text((60, 207), "ITEM", fontsize=10)
        page.insert_text((125, 207), "DESCRICAO", fontsize=10)
        page.insert_text((355, 207), "QTD", fontsize=10)
        page.insert_text((455, 207), "TOTAL", fontsize=10)

        page.insert_text((65, 252), "01", fontsize=10)
        page.insert_text((125, 252), "Equipamento A", fontsize=10)
        page.insert_text((365, 252), "10", fontsize=10)
        page.insert_text((455, 252), "1.500,00", fontsize=10)

        page.insert_text((65, 297), "02", fontsize=10)
        page.insert_text((125, 297), "Equipamento B", fontsize=10)
        page.insert_text((365, 297), "25", fontsize=10)
        page.insert_text((455, 297), "2.350,00", fontsize=10)

        page.insert_text((60, 342), "VALOR TOTAL APURADO", fontsize=10)
        page.insert_text((455, 342), "3.850,00", fontsize=10)

        raster_doc = self._rasterize_doc_to_image_pdf(vec_doc, dpi=200)
        vec_doc.close()

        try:
            r_page = raster_doc[0]
            assert r_page.get_text("text").strip() == ""
            grids = TableExtractor.extract_tables(r_page, page_number=1, method="lattice")
        finally:
            raster_doc.close()

        assert len(grids) == 1
        grid = grids[0]
        assert grid.row_count == 4
        assert grid.col_count == 4
        assert any(c.colspan >= 3 for c in grid.cells)
        nums = [c.numeric_value for c in grid.cells if c.numeric_value is not None]
        assert 1500.0 in nums
        assert 2350.0 in nums
        assert 3850.0 in nums

        out_xlsx = str(tmp_path / "raster_lattice.xlsx")
        ExcelExporter.export_grids_to_excel(grids, out_xlsx, add_total_sum_row=True)
        wb = openpyxl.load_workbook(out_xlsx, data_only=False)
        assert "=SUM(" in str(wb.active.cell(row=5, column=4).value)
        wb.close()

    def test_rasterized_stream_borderless_table_and_prose_rejection(self):
        """Extrai tabela aberta rasterizada no modo Stream e rejeita folha só com texto/carimbo."""
        # 1. Tabela aberta sem bordas em documento rasterizado
        vec_doc = fitz.open()
        page = vec_doc.new_page(width=595, height=842)
        rows = [
            ("Codigo", "Unidade", "Despesa"),
            ("101", "SUBAC", "1.200,00"),
            ("102", "ADG", "2.450,50"),
            ("103", "COAUD", "850,00"),
        ]
        for idx, (c1, c2, c3) in enumerate(rows):
            yy = 140 + idx * 32
            page.insert_text((60, yy), c1, fontsize=11)
            page.insert_text((190, yy), c2, fontsize=11)
            page.insert_text((360, yy), c3, fontsize=11)

        raster_doc = self._rasterize_doc_to_image_pdf(vec_doc, dpi=200)
        vec_doc.close()
        try:
            stream_grids = TableExtractor.extract_tables(raster_doc[0], page_number=1, method="stream")
        finally:
            raster_doc.close()

        assert len(stream_grids) == 1
        assert stream_grids[0].row_count == 4
        assert stream_grids[0].col_count == 3
        nums = [c.numeric_value for c in stream_grids[0].cells if c.numeric_value is not None]
        assert 1200.0 in nums
        assert 2450.5 in nums
        assert 850.0 in nums

        # 2. Folha rasterizada com cabeçalho + carimbo lateral (sem tabela real)
        prose_doc = fitz.open()
        pp = prose_doc.new_page(width=595, height=842)
        pp.draw_rect(pp.rect, color=None, fill=(0.98, 0.97, 0.94))
        pp.insert_text((45, 70), "PREFEITURA MUNICIPAL", fontsize=12)
        pp.insert_text((45, 95), "CONTROLADORIA GERAL", fontsize=10)
        pp.draw_rect((420, 50, 550, 115), color=(0.1, 0.2, 0.6), width=1.0)
        pp.insert_text((435, 75), "PROTOCOLO", fontsize=9)
        pp.insert_text((435, 95), "FLS 010", fontsize=9)
        pp.insert_text((45, 180), "Relatorio corrido sem tabelas estruturadas para extracao.", fontsize=11)

        raster_prose = self._rasterize_doc_to_image_pdf(prose_doc, dpi=200)
        prose_doc.close()
        try:
            assert TableExtractor.extract_tables(raster_prose[0], page_number=1, method="lattice") == []
            assert TableExtractor.extract_tables(raster_prose[0], page_number=1, method="stream") == []
        finally:
            raster_prose.close()
