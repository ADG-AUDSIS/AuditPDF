"""
Formulários e parâmetros contextuais para as 14 ferramentas oficiais do AuditPDF.
AuditPDF - CGM-Rio.
"""
from typing import Dict, Any
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QComboBox, QCheckBox,
    QTextEdit, QRadioButton, QSpinBox
)
from src.db.repository import get_all_prompt_rules, toggle_prompt_rule

class BaseToolOptionsWidget(QWidget):
    """Classe base para os formulários de opções de cada ferramenta."""
    def get_options(self) -> Dict[str, Any]:
        return {}

    def reset_options(self) -> None:
        """Restaura os valores padrão dos controles da ferramenta."""
        pass

# 1. OCR & PDF/A
class OCROptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        layout.addWidget(QLabel("<b>Idioma do Documento:</b>"))
        self.combo_lang = QComboBox()
        self.combo_lang.addItems(["Português (Brasil)", "Inglês", "Espanhol"])
        layout.addWidget(self.combo_lang)

        self.chk_force_ocr = QCheckBox("Forçar OCR (reprocessar todas as páginas)")
        layout.addWidget(self.chk_force_ocr)

        layout.addWidget(QLabel("<b>Perfil de Preservação:</b>"))
        self.combo_pdfa = QComboBox()
        self.combo_pdfa.addItems(["PDF/A-1b (Padrão CGM)", "PDF/A-2b", "Manter formato atual"])
        layout.addWidget(self.combo_pdfa)

        self.chk_deskew = QCheckBox("Auto-deskew (corrigir inclinação de escaneamento)")
        self.chk_deskew.setChecked(True)
        layout.addWidget(self.chk_deskew)

        self.chk_blank = QCheckBox("Remover páginas em branco detectadas")
        layout.addWidget(self.chk_blank)

    def get_options(self) -> Dict[str, Any]:
        lang_txt = self.combo_lang.currentText()
        if "Português" in lang_txt:
            lang_code = "por"
        elif "Espanhol" in lang_txt:
            lang_code = "spa"
        else:
            lang_code = "eng"
        return {
            "lang": lang_code,
            "force_ocr": self.chk_force_ocr.isChecked(),
            "pdfa_profile": self.combo_pdfa.currentText(),
            "auto_deskew": self.chk_deskew.isChecked(),
            "remove_blank": self.chk_blank.isChecked(),
        }

    def reset_options(self) -> None:
        self.combo_lang.setCurrentIndex(0)
        self.chk_force_ocr.setChecked(False)
        self.combo_pdfa.setCurrentIndex(0)
        self.chk_deskew.setChecked(True)
        self.chk_blank.setChecked(False)

# 2. Tabelas para Excel
class TablesOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        layout.addWidget(QLabel("<b>Método de Detecção:</b>"))
        self.rb_lattice = QRadioButton("Grade Estruturada (Lattice / Linhas demarcadas)")
        self.rb_lattice.setChecked(True)
        self.rb_stream = QRadioButton("Tabela Aberta Sem Bordas (Stream / Espaçamento)")
        layout.addWidget(self.rb_lattice)
        layout.addWidget(self.rb_stream)

        self.chk_spans = QCheckBox("Mesclar Células Idênticas / Spans Detectados")
        self.chk_spans.setChecked(True)
        layout.addWidget(self.chk_spans)

        self.chk_float = QCheckBox("Converter moedas em float puro (=SOMA())")
        self.chk_float.setChecked(True)
        layout.addWidget(self.chk_float)

        self.chk_total_row = QCheckBox("Inserir Linha de Total Geral ao final")
        self.chk_total_row.setChecked(True)
        layout.addWidget(self.chk_total_row)

    def get_options(self) -> Dict[str, Any]:
        return {
            "method": "lattice" if self.rb_lattice.isChecked() else "stream",
            "merge_spans": self.chk_spans.isChecked(),
            "convert_float": self.chk_float.isChecked(),
            "add_total_sum": self.chk_total_row.isChecked(),
        }

    def reset_options(self) -> None:
        self.rb_lattice.setChecked(True)
        self.chk_spans.setChecked(True)
        self.chk_float.setChecked(True)
        self.chk_total_row.setChecked(True)

# 3. AuditNER
class NEROptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        layout.addWidget(QLabel("<b>Entidades a Mapear:</b>"))
        self.chk_cpf = QCheckBox("CPFs com Validação Módulo 11 (Receita Federal)")
        self.chk_cpf.setChecked(True)
        layout.addWidget(self.chk_cpf)

        self.chk_cnpj = QCheckBox("CNPJs Institucionais e Fornecedores")
        self.chk_cnpj.setChecked(True)
        layout.addWidget(self.chk_cnpj)

        self.chk_valor = QCheckBox("Valores Monetários em Reais (R$)")
        self.chk_valor.setChecked(True)
        layout.addWidget(self.chk_valor)

        self.chk_data = QCheckBox("Datas Processuais")
        self.chk_data.setChecked(True)
        layout.addWidget(self.chk_data)

    def get_options(self) -> Dict[str, Any]:
        return {
            "scan_cpf": self.chk_cpf.isChecked(),
            "scan_cnpj": self.chk_cnpj.isChecked(),
            "scan_valor": self.chk_valor.isChecked(),
            "scan_data": self.chk_data.isChecked(),
        }

    def reset_options(self) -> None:
        self.chk_cpf.setChecked(True)
        self.chk_cnpj.setChecked(True)
        self.chk_valor.setChecked(True)
        self.chk_data.setChecked(True)

# 4. IA Local
class AIOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel("<b>Diretrizes Institucionais CGM-Rio (8 Regras):</b>"))
        self.rule_checkboxes = {}
        self.rule_defaults = {}
        rules = get_all_prompt_rules()
        for r in rules:
            chk = QCheckBox(f"{r['code']} — {r['title']}")
            chk.setToolTip(r.get("description", ""))
            is_act = bool(r["is_active"])
            chk.setChecked(is_act)
            rule_id = r["id"]
            chk.toggled.connect(lambda checked, rid=rule_id: toggle_prompt_rule(rid, checked))
            layout.addWidget(chk)
            self.rule_checkboxes[r["code"]] = chk
            self.rule_defaults[r["code"]] = is_act

        layout.addWidget(QLabel("<b>Prompt Customizado do Auditor:</b>"))
        self.prompt_edit = QTextEdit()
        self.prompt_edit.setMinimumHeight(68)
        self.prompt_edit.setMaximumHeight(96)
        self.prompt_edit.setPlaceholderText("Ex: Extraia assinaturas dos fiscais e carimbos de protocolo...")
        layout.addWidget(self.prompt_edit)

    def get_options(self) -> Dict[str, Any]:
        active_codes = [c for c, chk in self.rule_checkboxes.items() if chk.isChecked()]
        return {
            "active_rules": active_codes,
            "custom_prompt": self.prompt_edit.toPlainText().strip(),
        }

    def reset_options(self) -> None:
        for code, chk in self.rule_checkboxes.items():
            chk.setChecked(self.rule_defaults.get(code, True))
        self.prompt_edit.clear()

# 5. Juntar PDFs (Merge)
class MergeOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        lbl = QLabel("Combine múltiplos processos em ordem contínua sem recompressão com perdas.")
        lbl.setWordWrap(True)
        layout.addWidget(lbl)
        self.chk_lossless = QCheckBox("Preservar fluxos de imagem originais (lossless)")
        self.chk_lossless.setChecked(True)
        layout.addWidget(self.chk_lossless)

    def get_options(self) -> Dict[str, Any]:
        return {"lossless": self.chk_lossless.isChecked()}

    def reset_options(self) -> None:
        self.chk_lossless.setChecked(True)

# 6. Comparar
class CompareOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("Compara o documento aberto contra uma segunda versão folha a folha.")
        lbl.setWordWrap(True)
        layout.addWidget(lbl)

    def get_options(self) -> Dict[str, Any]:
        return {}

# 7. Comprimir
class CompressOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(QLabel("<b>Nível de Otimização SEI-Rio:</b>"))
        self.combo = QComboBox()
        self.combo.addItems(["Equilibrada (Recomendada para autos)", "Leve (Máxima fidelidade)", "Forte (Redução máxima)"])
        layout.addWidget(self.combo)

    def get_options(self) -> Dict[str, Any]:
        txt = self.combo.currentText()
        if "Equilibrada" in txt:
            lvl = "balanced"
        elif "Forte" in txt:
            lvl = "strong"
        else:
            lvl = "light"
        return {"level": lvl}

    def reset_options(self) -> None:
        self.combo.setCurrentIndex(0)

# 8. Converter
class ConvertOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(QLabel("<b>Formato de Saída:</b>"))
        self.combo = QComboBox()
        self.combo.addItems(["Word (.docx)", "Texto Puro (.txt)"])
        layout.addWidget(self.combo)

    def get_options(self) -> Dict[str, Any]:
        return {"target_format": "docx" if "Word" in self.combo.currentText() else "txt"}

    def reset_options(self) -> None:
        self.combo.setCurrentIndex(0)

# 9. Recortar (Crop)
class CropOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(QLabel("<b>Margens de Recorte Uniforme (mm):</b>"))
        self.spin = QSpinBox()
        self.spin.setRange(1, 50)
        self.spin.setValue(10)
        self.spin.setSuffix(" mm")
        layout.addWidget(self.spin)

    def get_options(self) -> Dict[str, Any]:
        return {"margin_mm": self.spin.value()}

    def reset_options(self) -> None:
        self.spin.setValue(10)

# 10. Girar
class RotateOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(QLabel("<b>Ângulo de Rotação:</b>"))
        self.combo_deg = QComboBox()
        self.combo_deg.addItems(["90° no Sentido Horário", "180° Invertido", "90° Anti-horário (270°)"])
        layout.addWidget(self.combo_deg)

        layout.addWidget(QLabel("<b>Escopo das Folhas:</b>"))
        self.combo_scope = QComboBox()
        self.combo_scope.addItems(["Folha Atual Selecionada", "Todas as Folhas do Processo"])
        layout.addWidget(self.combo_scope)

    def get_options(self) -> Dict[str, Any]:
        deg = 90
        if "180" in self.combo_deg.currentText():
            deg = 180
        elif "270" in self.combo_deg.currentText() or "Anti" in self.combo_deg.currentText():
            deg = 270
        return {"degrees": deg, "all_pages": "Todas" in self.combo_scope.currentText()}

    def reset_options(self) -> None:
        self.combo_deg.setCurrentIndex(0)
        self.combo_scope.setCurrentIndex(0)

# 11. Dividir (Split)
class SplitOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(QLabel("<b>Dividir a cada N páginas:</b>"))
        self.spin = QSpinBox()
        self.spin.setRange(1, 500)
        self.spin.setValue(50)
        self.spin.setSuffix(" páginas")
        layout.addWidget(self.spin)

    def get_options(self) -> Dict[str, Any]:
        return {"pages_per_volume": self.spin.value()}

    def reset_options(self) -> None:
        self.spin.setValue(50)

# 12. Tarja LGPD (Redact)
class RedactOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.chk_auto_cpf = QCheckBox("Tarjar automaticamente todos os CPFs detectados")
        self.chk_auto_cpf.setChecked(True)
        layout.addWidget(self.chk_auto_cpf)

        self.chk_auto_cnpj = QCheckBox("Tarjar automaticamente todos os CNPJs detectados")
        self.chk_auto_cnpj.setChecked(True)
        layout.addWidget(self.chk_auto_cnpj)

    def get_options(self) -> Dict[str, Any]:
        return {
            "redact_cpfs": self.chk_auto_cpf.isChecked(),
            "redact_cnpjs": self.chk_auto_cnpj.isChecked(),
        }

    def reset_options(self) -> None:
        self.chk_auto_cpf.setChecked(True)
        self.chk_auto_cnpj.setChecked(True)

# 13. Remover Páginas
class RemovePagesOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.chk_del_marked = QCheckBox("Remover folhas marcadas para exclusão no Grid")
        self.chk_del_marked.setChecked(True)
        layout.addWidget(self.chk_del_marked)

        self.chk_del_blank = QCheckBox("Remover automaticamente páginas em branco detectadas")
        layout.addWidget(self.chk_del_blank)

    def get_options(self) -> Dict[str, Any]:
        return {
            "remove_marked": self.chk_del_marked.isChecked(),
            "remove_blank": self.chk_del_blank.isChecked(),
        }

    def reset_options(self) -> None:
        self.chk_del_marked.setChecked(True)
        self.chk_del_blank.setChecked(False)

# 14. Ajuste Visual
class VisualAdjustOptionsWidget(BaseToolOptionsWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.chk_deskew = QCheckBox("Auto-deskew (corrigir rotação torta)")
        self.chk_deskew.setChecked(True)
        layout.addWidget(self.chk_deskew)

        self.chk_clean = QCheckBox("Realce de contraste (CLAHE) e eliminação de ruídos")
        self.chk_clean.setChecked(True)
        layout.addWidget(self.chk_clean)

    def get_options(self) -> Dict[str, Any]:
        return {"deskew": self.chk_deskew.isChecked(), "denoise": self.chk_clean.isChecked()}

    def reset_options(self) -> None:
        self.chk_deskew.setChecked(True)
        self.chk_clean.setChecked(True)

def create_tool_options_widget(tool_id: str) -> BaseToolOptionsWidget:
    """Fábrica de formulários para as 14 ferramentas."""
    factories = {
        "ocr": OCROptionsWidget,
        "tables": TablesOptionsWidget,
        "auditner": NEROptionsWidget,
        "local-ai": AIOptionsWidget,
        "merge": MergeOptionsWidget,
        "compare": CompareOptionsWidget,
        "compress": CompressOptionsWidget,
        "convert": ConvertOptionsWidget,
        "crop": CropOptionsWidget,
        "rotate": RotateOptionsWidget,
        "split": SplitOptionsWidget,
        "redact": RedactOptionsWidget,
        "remove-pages": RemovePagesOptionsWidget,
        "visual-adjust": VisualAdjustOptionsWidget,
    }
    widget_cls = factories.get(tool_id, BaseToolOptionsWidget)
    return widget_cls()
