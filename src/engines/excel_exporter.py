"""
Exportador de tabelas contábeis para Microsoft Excel (.xlsx) via openpyxl.
Garante tipagem float IEEE-754 e compatibilidade imediata com a fórmula =SOMA() (SAD v1.0 / RF02 / RNF02).
AuditPDF - CGM-Rio.
"""
import logging
from pathlib import Path
from typing import List, Optional
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from src.engines.table_extractor import TableGrid

logger = logging.getLogger("AuditPDF.ExcelExporter")

# Formato numérico oficial contábil brasileiro do Excel
FORMAT_CURRENCY_BRL = 'R$ #,##0.00;[Red]-R$ #,##0.00'
FORMAT_NUMBER_INT = '#,##0'

class ExcelExporter:
    """Gera arquivos .xlsx auditáveis com valores somáveis pelo Microsoft Excel."""

    @classmethod
    def export_grids_to_excel(
        cls,
        grids: List[TableGrid],
        output_filepath: str,
        add_total_sum_row: bool = True,
    ) -> str:
        """
        Cria uma planilha Excel consolidando todas as grades extraídas em abas separadas por folha.
        """
        out_path = Path(output_filepath)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        wb = openpyxl.Workbook()
        # Remove a aba default criada vazia
        default_sheet = wb.active

        # Estilos corporativos CGM-Rio
        header_fill = PatternFill(start_color="293241", end_color="293241", fill_type="solid")
        header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
        regular_font = Font(name="Segoe UI", size=10)
        total_font = Font(name="Segoe UI", size=11, bold=True, color="003366")
        
        thin_border = Border(
            left=Side(style="thin", color="DDE2E5"),
            right=Side(style="thin", color="DDE2E5"),
            top=Side(style="thin", color="DDE2E5"),
            bottom=Side(style="thin", color="DDE2E5"),
        )
        total_top_border = Border(top=Side(style="thin", color="003366"), bottom=Side(style="double", color="003366"))

        first_sheet = True
        for grid in grids:
            sheet_title = f"Fls_{grid.page_number}_Tab{grid.table_index}"[:31]
            if first_sheet:
                ws = default_sheet
                ws.title = sheet_title
                first_sheet = False
            else:
                ws = wb.create_sheet(title=sheet_title)

            # Monta matriz 2D das células
            matrix: List[List[Optional[Any]]] = [
                [None for _ in range(grid.col_count)] for _ in range(grid.row_count)
            ]
            for cell in grid.cells:
                if 0 <= cell.row_idx < grid.row_count and 0 <= cell.col_idx < grid.col_count:
                    matrix[cell.row_idx][cell.col_idx] = cell

            # Escreve células no Excel (1-based no openpyxl)
            numeric_cols = set()

            for r_idx in range(grid.row_count):
                excel_row = r_idx + 1
                is_header = (r_idx == 0)

                for c_idx in range(grid.col_count):
                    excel_col = c_idx + 1
                    cell_data = matrix[r_idx][c_idx]
                    xl_cell = ws.cell(row=excel_row, column=excel_col)
                    xl_cell.border = thin_border

                    if is_header:
                        xl_cell.fill = header_fill
                        xl_cell.font = header_font
                        xl_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                        xl_cell.value = cell_data.raw_text if cell_data else ""
                    else:
                        xl_cell.font = regular_font
                        if cell_data and cell_data.numeric_value is not None:
                            # CRÍTICO: Atribui float nativo IEEE-754
                            xl_cell.value = cell_data.numeric_value
                            xl_cell.number_format = FORMAT_CURRENCY_BRL
                            xl_cell.alignment = Alignment(horizontal="right", vertical="center")
                            numeric_cols.add(excel_col)
                        else:
                            xl_cell.value = cell_data.raw_text if cell_data else ""
                            xl_cell.alignment = Alignment(horizontal="left", vertical="center")

            # Aplica mesclagem de células detectadas (protegido contra sobreposição)
            for cell in grid.cells:
                if cell.rowspan > 1 or cell.colspan > 1:
                    start_r = cell.row_idx + 1
                    start_c = cell.col_idx + 1
                    end_r = min(grid.row_count, start_r + cell.rowspan - 1)
                    end_c = min(grid.col_count, start_c + cell.colspan - 1)
                    if end_r >= start_r and end_c >= start_c:
                        try:
                            ws.merge_cells(
                                start_row=start_r,
                                start_column=start_c,
                                end_row=end_r,
                                end_column=end_c,
                            )
                        except ValueError as exc_merge:
                            logger.debug(f"Mesclagem ignorada por sobreposição: {exc_merge}")

            # Insere Linha Automática de Soma (=SOMA()) se houver colunas numéricas
            if add_total_sum_row and numeric_cols and grid.row_count > 1:
                total_row_idx = grid.row_count + 1
                label_cell = ws.cell(row=total_row_idx, column=1, value="TOTAL GERAL")
                label_cell.font = total_font
                label_cell.border = total_top_border

                for col_idx in numeric_cols:
                    col_letter = get_column_letter(col_idx)
                    sum_cell = ws.cell(row=total_row_idx, column=col_idx)
                    # Fórmula compatível com Excel em português e inglês
                    sum_cell.value = f"=SUM({col_letter}2:{col_letter}{grid.row_count})"
                    sum_cell.number_format = FORMAT_CURRENCY_BRL
                    sum_cell.font = total_font
                    sum_cell.border = total_top_border
                    sum_cell.alignment = Alignment(horizontal="right", vertical="center")

            # Ajusta larguras de coluna automaticamente
            for col in ws.columns:
                max_len = max(len(str(c.value or "")) for c in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

        wb.save(str(out_path))
        wb.close()
        logger.info(f"Exportação para Excel concluída: {output_filepath}")
        return str(out_path)
