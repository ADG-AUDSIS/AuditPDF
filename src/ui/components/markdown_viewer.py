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
Visualizador integrado de documentos Markdown (.md) com suporte a zoom, cópia e busca textual.
AuditPDF - CGM-Rio.
Opera 100% offline via QTextBrowser nativo do Qt6.
"""
import re
from typing import Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import (
    QFont,
    QKeySequence,
    QShortcut,
    QTextBlockFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QApplication, QFrame, QTextBrowser, QVBoxLayout, QWidget


class _OfflineMarkdownBrowser(QTextBrowser):
    """QTextBrowser isolado que bloqueia o carregamento de qualquer recurso externo remoto."""

    def loadResource(self, resource_type: int, name: QUrl):  # type: ignore[override]
        scheme = (name.scheme() or "").lower()
        if scheme in ("http", "https", "ftp", "ws", "wss"):
            return None
        return super().loadResource(resource_type, name)


class MarkdownDocumentViewer(QFrame):
    """Visualizador de arquivos Markdown integrado ao palco central."""

    zoom_changed = Signal(float)
    text_copied = Signal(str)

    BASE_FONT_PT = 11.0
    LINE_HEIGHT_PERCENT = 155.0
    BLOCK_TOP_MARGIN_PX = 7.0
    BLOCK_BOTTOM_MARGIN_PX = 7.0

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("MarkdownViewerStage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._current_zoom: float = 1.0
        self._raw_markdown: str = ""
        self._file_path: str = ""
        self._last_query: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(0)

        self.browser = _OfflineMarkdownBrowser(self)
        self.browser.setObjectName("MarkdownTextBrowser")
        self.browser.setReadOnly(True)
        self.browser.setOpenExternalLinks(False)
        self.browser.setOpenLinks(False)
        self.browser.setFrameShape(QFrame.Shape.NoFrame)
        self._apply_zoom_font()
        layout.addWidget(self.browser)

        self._copy_shortcut = QShortcut(QKeySequence.StandardKey.Copy, self, self.copy_selected_text)
        self._copy_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._select_all_shortcut = QShortcut(QKeySequence.StandardKey.SelectAll, self, self.select_all_text)
        self._select_all_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def _apply_zoom_font(self) -> None:
        font = QFont("Barlow Semi Condensed")
        font.setPointSizeF(round(self.BASE_FONT_PT * self._current_zoom, 1))
        self.browser.setFont(font)
        if getattr(self, "_raw_markdown", ""):
            self._apply_document_spacing()

    @staticmethod
    def _is_horizontal_rule(line_stripped: str) -> bool:
        return bool(re.match(r"^([-*_])\s*\1\s*\1[\s\-*_]*$", line_stripped))

    @staticmethod
    def _is_heading(line_stripped: str) -> bool:
        return bool(re.match(r"^#{1,6}\s", line_stripped))

    @staticmethod
    def _is_list_or_quote(line_stripped: str) -> bool:
        return bool(re.match(r"^(?:[-*+]\s+|\d+[.)]\s+|>\s?)", line_stripped))

    @classmethod
    def _format_markdown_for_display(cls, content: str) -> str:
        """
        Preserva quebras de linha simples e tags <br> da transcrição para que o
        QTextBrowser não colapse linhas consecutivas em um bloco único.
        """
        if not content:
            return ""

        normalized = content.replace("\r\n", "\n").replace("\r", "\n")
        raw_lines = normalized.split("\n")
        expanded_lines: list[str] = []
        in_fence = False

        for raw_line in raw_lines:
            s = raw_line.strip()
            if s.startswith("```") or s.startswith("~~~"):
                in_fence = not in_fence
                expanded_lines.append(raw_line)
                continue
            if in_fence:
                expanded_lines.append(raw_line)
                continue
            if s.startswith("|") or s.endswith("|"):
                expanded_lines.append(re.sub(r"(?i)<br\s*/?>", " / ", raw_line))
            else:
                parts = re.sub(r"(?i)<br\s*/?>", "\n", raw_line).split("\n")
                expanded_lines.extend(parts)

        formatted: list[str] = []
        in_fence = False
        total = len(expanded_lines)

        for i, line in enumerate(expanded_lines):
            s = line.strip()
            if s.startswith("```") or s.startswith("~~~"):
                in_fence = not in_fence
                formatted.append(line)
                continue
            if in_fence or not s:
                formatted.append(line)
                continue
            if cls._is_heading(s) or cls._is_horizontal_rule(s) or cls._is_list_or_quote(s):
                formatted.append(line)
                continue
            if s.startswith("|") or s.endswith("|"):
                formatted.append(line)
                continue

            if i + 1 < total:
                next_s = expanded_lines[i + 1].strip()
                if (
                    next_s
                    and not cls._is_heading(next_s)
                    and not next_s.startswith("```")
                    and not next_s.startswith("~~~")
                    and not cls._is_horizontal_rule(next_s)
                    and not cls._is_list_or_quote(next_s)
                    and not (next_s.startswith("|") or next_s.endswith("|"))
                    and not line.endswith("  ")
                    and not line.endswith("\\")
                ):
                    line = line.rstrip(" \t") + "  "

            formatted.append(line)

        return "\n".join(formatted)

    def _apply_document_spacing(self) -> None:
        """Aplica entrelinha e espaçamento vertical confortável entre blocos no documento."""
        doc = self.browser.document()
        if doc is None:
            return
        zoom = self._current_zoom
        prop_type = QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
        block = doc.begin()
        while block.isValid():
            cursor = QTextCursor(block)
            fmt = block.blockFormat()
            if cursor.currentTable() is not None:
                fmt.setLineHeight(135.0, prop_type)
                fmt.setTopMargin(round(3.0 * zoom, 1))
                fmt.setBottomMargin(round(3.0 * zoom, 1))
            elif fmt.headingLevel() > 0:
                fmt.setLineHeight(140.0, prop_type)
                fmt.setTopMargin(round(14.0 * zoom, 1))
                fmt.setBottomMargin(round(8.0 * zoom, 1))
            else:
                fmt.setLineHeight(self.LINE_HEIGHT_PERCENT, prop_type)
                fmt.setTopMargin(round(self.BLOCK_TOP_MARGIN_PX * zoom, 1))
                fmt.setBottomMargin(round(self.BLOCK_BOTTOM_MARGIN_PX * zoom, 1))
            cursor.setBlockFormat(fmt)
            block = block.next()

    def set_markdown_content(self, content: str, file_path: str = "") -> None:
        """Define o conteúdo Markdown bruto e renderiza no visualizador."""
        self._raw_markdown = content or ""
        self._file_path = file_path
        self._last_query = ""
        display_md = self._format_markdown_for_display(self._raw_markdown)
        self.browser.setMarkdown(display_md)
        self._apply_document_spacing()
        cursor = self.browser.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.browser.setTextCursor(cursor)

    def get_markdown_content(self) -> str:
        """Retorna o conteúdo Markdown bruto atualmente carregado."""
        return self._raw_markdown

    def set_zoom(self, zoom: float) -> None:
        """Ajusta o fator de zoom (0.5x a 3.0x) do texto Markdown."""
        import math
        try:
            z_val = float(zoom)
        except (TypeError, ValueError):
            return
        if not math.isfinite(z_val):
            return
        new_zoom = round(max(0.5, min(z_val, 3.0)), 2)
        if new_zoom != self._current_zoom:
            self._current_zoom = new_zoom
            self._apply_zoom_font()
            self.zoom_changed.emit(self._current_zoom)

    def get_zoom(self) -> float:
        return self._current_zoom

    def reset_zoom(self) -> None:
        self.set_zoom(1.0)

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self.set_zoom(self._current_zoom + 0.15)
            elif delta < 0:
                self.set_zoom(self._current_zoom - 0.15)
            event.accept()
            return
        super().wheelEvent(event)

    def copy_selected_text(self) -> str:
        selected = (
            self.browser.textCursor()
            .selectedText()
            .replace("\u2029", "\n")
            .replace("\u2028", "\n")
        )
        if selected:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(selected)
            self.text_copied.emit(selected)
            return selected
        return ""

    def select_all_text(self) -> str:
        self.browser.selectAll()
        return (
            self.browser.textCursor()
            .selectedText()
            .replace("\u2029", "\n")
            .replace("\u2028", "\n")
        )

    def clear_selection(self) -> None:
        cursor = self.browser.textCursor()
        cursor.clearSelection()
        self.browser.setTextCursor(cursor)

    def search_text(self, query: str) -> int:
        """Conta todas as ocorrências do termo e posiciona na primeira."""
        term = (query or "").strip()
        self._last_query = term
        if not term:
            self.clear_selection()
            return 0

        doc = self.browser.document()
        count = 0
        cursor = doc.find(term)
        while not cursor.isNull():
            count += 1
            cursor = doc.find(term, cursor)

        if count > 0:
            top_cursor = self.browser.textCursor()
            top_cursor.movePosition(QTextCursor.MoveOperation.Start)
            self.browser.setTextCursor(top_cursor)
            self.browser.find(term)
        else:
            self.clear_selection()
        return count

    def find_next(self, query: str = "") -> bool:
        term = (query or self._last_query).strip()
        if not term:
            return False
        self._last_query = term
        if self.browser.find(term):
            return True
        cursor = self.browser.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.browser.setTextCursor(cursor)
        return self.browser.find(term)

    def find_prev(self, query: str = "") -> bool:
        term = (query or self._last_query).strip()
        if not term:
            return False
        self._last_query = term
        if self.browser.find(term, QTextDocument.FindFlag.FindBackward):
            return True
        cursor = self.browser.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.browser.setTextCursor(cursor)
        return self.browser.find(term, QTextDocument.FindFlag.FindBackward)

    def clear_search(self) -> None:
        self._last_query = ""
        self.clear_selection()
