"""
Testes de acurácia numérica e calculabilidade no Microsoft Excel (=SOMA()).
Garante conformidade com SAD v1.0 / RF02 / RNF02.
"""
import pytest
import openpyxl
from pathlib import Path

from src.utils.formatters import parse_brazilian_currency_to_float
from src.engines.table_extractor import TableGrid, TableCell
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
