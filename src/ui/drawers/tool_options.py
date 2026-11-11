"""
Formulários e parâmetros contextuais para as ferramentas essenciais do AuditPDF.
Novo escopo estrito: OCR Híbrido, Tabelas para Excel, AuditNER e IA Local.
AuditPDF - CGM-Rio.
"""
from pathlib import Path
from typing import Dict, Any
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QCheckBox,
    QTextEdit, QRadioButton, QFrame, QLineEdit, QPushButton, QFileDialog
)
from PySide6.QtCore import Qt, QSize

from src.config.constants import (
    AVAILABLE_VLM_MODELS,
    get_model_display_name,
    resolve_model_path,
)
from src.config.settings import settings
from src.ui.components.icon_provider import IconProvider
from src.db.repository import get_all_prompt_rules, toggle_prompt_rule
from src.engines.local_ai_engine import VLMSession


def parse_page_selection(
    page_range_str: str,
    total_pages: int,
    current_page: int = 1,
    page_scope: str = "all",
) -> list[int]:
    """
    Converte o escopo ('all', 'current', 'custom') e string de páginas (ex: '1-5, 8, 11-13')
    em uma lista ordenada e sem duplicatas de números de páginas (1-based) dentro de 1..total_pages.
    Retorna [] se o intervalo informado for sintaticamente inválido ou não contiver páginas no intervalo do documento.
    """
    if total_pages <= 0:
        return []

    cleaned = (page_range_str or "").strip()

    if page_scope == "current" and not cleaned:
        return [max(1, min(current_page, total_pages))]

    if page_scope == "all" and not cleaned:
        return list(range(1, total_pages + 1))

    if page_scope == "custom" or bool(cleaned):
        if not cleaned:
            return []

        raw_parts = cleaned.replace(";", ",").split(",")
        selected_set = set()

        for raw_part in raw_parts:
            part = raw_part.strip()
            if not part:
                continue

            if "-" in part:
                tokens = part.split("-")
                if len(tokens) != 2:
                    return []
                start_s, end_s = tokens[0].strip(), tokens[1].strip()
                if not (start_s.isdigit() and end_s.isdigit()):
                    return []
                try:
                    a, b = int(start_s), int(end_s)
                except ValueError:
                    return []
                if a <= 0 or b <= 0:
                    return []
                if a > b:
                    a, b = b, a
                for p in range(a, b + 1):
                    if 1 <= p <= total_pages:
                        selected_set.add(p)
            else:
                if not part.isdigit():
                    return []
                try:
                    p = int(part)
                except ValueError:
                    return []
                if p <= 0:
                    return []
                if 1 <= p <= total_pages:
                    selected_set.add(p)

        return sorted(selected_set)

    return []


class BaseToolOptionsWidget(QWidget):
    """Classe base para os formulários de opções de cada ferramenta."""
    def get_options(self) -> Dict[str, Any]:
        return {}

    def reset_options(self) -> None:
        """Restaura os valores padrão dos controles da ferramenta."""
        pass

    def _init_vlm_model_and_status(
        self,
        layout: QVBoxLayout,
        include_fallback_note: bool = True,
    ) -> None:
        """
        Inicializa no topo do formulário o painel dinâmico de status da IA Local,
        o seletor de modelo GGUF (NuExtract3 vs Qwen3-VL 4B) e o checkbox de Thinking Mode.
        """
        self._vlm_include_fallback_note = include_fallback_note

        self.status_frame = QFrame()
        self.status_frame.setObjectName("AiStatusBox")
        status_layout = QVBoxLayout(self.status_frame)
        status_layout.setContentsMargins(8, 8, 8, 8)

        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        status_layout.addWidget(self.lbl_status)
        layout.addWidget(self.status_frame)
        self.status_frame.setVisible(False)
        self.status_frame.hide()

        layout.addWidget(QLabel("<b>Modelo de IA Local (.gguf):</b>"))
        self.combo_model = QComboBox()
        self.combo_model.setMinimumContentsLength(12)
        self.combo_model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for label_txt, rel_path in AVAILABLE_VLM_MODELS:
            self.combo_model.addItem(label_txt, rel_path)

        # Seleciona o modelo salvo nas configurações (ou NuExtract3 por padrão)
        saved_model = (settings.selected_model_path or "").strip()
        selected_idx = 0
        for i in range(self.combo_model.count()):
            item_path = str(self.combo_model.itemData(i))
            if saved_model and (
                item_path == saved_model
                or Path(item_path).name.lower() == Path(saved_model).name.lower()
            ):
                selected_idx = i
                break
        self.combo_model.setCurrentIndex(selected_idx)
        layout.addWidget(self.combo_model)

        self.chk_thinking = QCheckBox("Modo de Raciocínio Profundo (Thinking Mode — temp=0.6)")
        self.chk_thinking.setToolTip(
            "Habilita raciocínio deliberado passo a passo (thinking_mode=True, temperature=0.6) "
            "recomendado para o NuExtract3 em manuscritos complexos, carimbos sobrepostos e layouts difíceis."
        )
        self.chk_thinking.setChecked(False)
        layout.addWidget(self.chk_thinking)

        self.combo_model.currentIndexChanged.connect(self._on_vlm_model_changed)
        self._refresh_vlm_status()

    def _on_vlm_model_changed(self, index: int) -> None:
        model_rel = self.combo_model.currentData() or AVAILABLE_VLM_MODELS[0][1]
        settings.selected_model_path = str(model_rel)
        settings.vlm_model_variant = "NuExtract3" if "nuextract3" in str(model_rel).lower() else "4B"
        settings.save()
        self._refresh_vlm_status()

    def _refresh_vlm_status(self) -> None:
        if not hasattr(self, "lbl_status"):
            return
        model_rel = (
            self.combo_model.currentData()
            if hasattr(self, "combo_model")
            else settings.selected_model_path
        ) or AVAILABLE_VLM_MODELS[0][1]
        model_name = get_model_display_name(model_rel)
        try:
            avail = VLMSession.check_availability(model_path=resolve_model_path(model_rel))
            if avail.get("available", False):
                gpu_txt = "GPU detectada (CUDA acelerado)" if avail.get("gpu_supported") else "Apenas CPU (sem GPU dedicada)"
                ram_txt = f"{avail.get('free_ram_mb', 0):.0f} MB livres"
                status_text = (
                    f"<b>Status da IA Local ({model_name}):</b> Pronto para inferência.<br/>"
                    f"RAM livre: {ram_txt} | Aceleração: {gpu_txt}"
                )
            else:
                reason = avail.get("reason", "Modelo ou dependências não localizados")
                ram_txt = f"{avail.get('free_ram_mb', 0):.0f} MB livres"
                fallback_suffix = (
                    " O processamento utilizará o modo Rápido (Tesseract)."
                    if getattr(self, "_vlm_include_fallback_note", True)
                    else ""
                )
                status_text = (
                    f"<b>Status da IA Local ({model_name}):</b> Indisponível ({reason}).<br/>"
                    f"RAM livre: {ram_txt}.{fallback_suffix}"
                )
        except Exception as e:
            status_text = f"<b>Status da IA Local ({model_name}):</b> Não foi possível verificar ({e})."

        self.lbl_status.setText(status_text)

    def _init_page_selector(
        self,
        layout: QVBoxLayout,
        label_text: str = "<b>Páginas a Processar:</b>",
        include_export_only_toggle: bool = False,
    ) -> None:
        layout.addWidget(QLabel(label_text))

        self.combo_page_scope = QComboBox()
        self.combo_page_scope.setMinimumContentsLength(12)
        self.combo_page_scope.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_page_scope.addItem("Todas as páginas do documento", "all")
        self.combo_page_scope.addItem("Apenas a folha atual", "current")
        self.combo_page_scope.addItem("Páginas / Intervalo específico", "custom")
        layout.addWidget(self.combo_page_scope)

        self.pages_input = QLineEdit()
        self.pages_input.setObjectName("PagesRangeInput")
        self.pages_input.setPlaceholderText("Ex: 1-5, 8, 12-15 (ou deixe vazio p/ todas)")
        self.pages_input.setClearButtonEnabled(True)
        self.pages_input.setEnabled(False)
        layout.addWidget(self.pages_input)

        if include_export_only_toggle:
            self.chk_export_only_selected = QCheckBox("Salvar PDF contendo apenas as páginas selecionadas")
            self.chk_export_only_selected.setToolTip("Se desmarcado, mantém o PDF completo original e aplica o OCR apenas nas páginas escolhidas.")
            self.chk_export_only_selected.setChecked(False)
            self.chk_export_only_selected.setEnabled(False)
            layout.addWidget(self.chk_export_only_selected)

        self.combo_page_scope.currentIndexChanged.connect(self._on_page_scope_changed)
        self.pages_input.textChanged.connect(self._on_pages_input_changed)

    def _on_page_scope_changed(self, index: int) -> None:
        scope_data = self.combo_page_scope.currentData()
        is_custom = (scope_data == "custom" or index == 2)
        self.pages_input.setEnabled(is_custom)
        if not is_custom:
            self.pages_input.clear()
        if hasattr(self, "chk_export_only_selected"):
            is_subset = (scope_data in ("current", "custom") or index in (1, 2))
            self.chk_export_only_selected.setEnabled(is_subset)
            if not is_subset:
                self.chk_export_only_selected.setChecked(False)

    def _on_pages_input_changed(self, text: str) -> None:
        if text.strip() and self.combo_page_scope.currentData() != "custom":
            self.combo_page_scope.setCurrentIndex(2)

    def _init_output_selector(
        self,
        layout: QVBoxLayout,
        default_ext: str,
        file_filter: str,
        default_suffix: str,
        label_text: str = "<b>Local de Salvamento (Saída):</b>"
    ) -> None:
        self.output_label = QLabel(label_text)
        layout.addWidget(self.output_label)

        out_row = QHBoxLayout()
        out_row.setContentsMargins(0, 0, 0, 0)
        out_row.setSpacing(6)

        self.output_path_edit = QLineEdit()
        self.output_path_edit.setObjectName("OutputPathEdit")
        self.output_path_edit.setPlaceholderText("Mesma pasta do arquivo original (padrão)")
        self.output_path_edit.setClearButtonEnabled(True)

        self.btn_browse_output = QPushButton(" Escolher...")
        self.btn_browse_output.setObjectName("BtnBrowseOutput")
        self.btn_browse_output.setProperty("class", "btn-icon-folder")
        self.btn_browse_output.setIcon(IconProvider.get_icon("folder-open", color="#293241", size=14))
        self.btn_browse_output.setIconSize(QSize(14, 14))
        self.btn_browse_output.setCursor(Qt.PointingHandCursor)
        self.btn_browse_output.setToolTip("Escolher pasta e nome onde o arquivo será salvo")
        self.btn_browse_output.clicked.connect(lambda: self._browse_output_path(default_ext, file_filter, default_suffix))

        out_row.addWidget(self.output_path_edit, stretch=1)
        out_row.addWidget(self.btn_browse_output)
        layout.addLayout(out_row)

    def _browse_output_path(self, default_ext: str, file_filter: str, default_suffix: str) -> None:
        current_val = self.output_path_edit.text().strip() if hasattr(self, "output_path_edit") else ""
        if current_val:
            suggested_path = current_val
        else:
            win = self.window()
            current_file_path = getattr(win, "current_file_path", None)
            if current_file_path:
                suggested_path = str(Path(current_file_path).parent / f"{Path(current_file_path).stem}{default_suffix}{default_ext}")
            elif settings.workspace_dir:
                suggested_path = str(Path(settings.workspace_dir) / f"documento{default_suffix}{default_ext}")
            else:
                suggested_path = f"documento{default_suffix}{default_ext}"

        chosen, _ = QFileDialog.getSaveFileName(self, "Escolher Onde Salvar o Arquivo", suggested_path, file_filter)
        if chosen:
            if not chosen.lower().endswith(default_ext.lower()):
                chosen = f"{chosen}{default_ext}"
            self.output_path_edit.setText(chosen)
            settings.workspace_dir = str(Path(chosen).parent)
            settings.save()


# 1. OCR & PDF/A Híbrido com IA Local
class OCROptionsWidget(BaseToolOptionsWidget):
    """
    Formulário do pipeline unificado de OCR e geração de PDF/A pesquisável.
    Integra seleção de motor (Híbrido IA / Rápido Tesseract / Máxima Precisão VLM),
    seletor de modelo VLM (NuExtract3 / Qwen3-VL), Thinking Mode,
    telemetria de prontidão do modelo local e opções de pós-processamento.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # 1. Painel informativo de status da IA Local + Seletor de Modelo (.gguf) + Thinking Mode
        self._init_vlm_model_and_status(layout, include_fallback_note=True)

        # Seletor de Páginas
        self._init_page_selector(layout, "<b>Páginas para Aplicar OCR:</b>", include_export_only_toggle=True)

        # 2. Motor de Reconhecimento
        layout.addWidget(QLabel("<b>Motor de Reconhecimento:</b>"))
        self.combo_mode = QComboBox()
        # Impede que textos longos nos itens do combobox forcem largura mínima maior que os 360px da gaveta lateral
        self.combo_mode.setMinimumContentsLength(12)
        self.combo_mode.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_mode.addItem("Híbrido IA (Recomendado — Tesseract + NuExtract3 / VLM)", "hybrid")
        self.combo_mode.addItem("Rápido (Somente Tesseract)", "fast")
        self.combo_mode.addItem("Máxima Precisão (IA em todos os blocos)", "accurate")
        layout.addWidget(self.combo_mode)

        # 3. Idioma do Documento
        layout.addWidget(QLabel("<b>Idioma do Documento:</b>"))
        self.combo_lang = QComboBox()
        # Impede que textos longos forcem largura excessiva na gaveta lateral
        self.combo_lang.setMinimumContentsLength(12)
        self.combo_lang.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_lang.addItem("Português (Brasil)", "por")
        self.combo_lang.addItem("Inglês", "eng")
        layout.addWidget(self.combo_lang)

        # 4. Checkboxes e controles
        self.chk_handwriting = QCheckBox("Detectar manuscritos, carimbos e assinaturas (VLM)")
        self.chk_handwriting.setChecked(True)
        layout.addWidget(self.chk_handwriting)

        layout.addWidget(QLabel("<b>Páginas que já têm texto:</b>"))
        self.combo_existing_text = QComboBox()
        # Impede que textos longos forcem largura excessiva na gaveta lateral
        self.combo_existing_text.setMinimumContentsLength(12)
        self.combo_existing_text.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_existing_text.addItem("Manter texto existente", False)
        self.combo_existing_text.addItem("Refazer OCR (substituir camada invisível)", True)
        layout.addWidget(self.combo_existing_text)

        # Atributo chk_force_ocr mantido para compatibilidade
        self.chk_force_ocr = QCheckBox("Refazer OCR (substituir camada invisível)")
        self.chk_force_ocr.setVisible(False)
        layout.addWidget(self.chk_force_ocr)

        self.combo_existing_text.currentIndexChanged.connect(
            lambda idx: self.chk_force_ocr.setChecked(idx == 1)
        )
        self.chk_force_ocr.toggled.connect(
            lambda checked: self.combo_existing_text.setCurrentIndex(1 if checked else 0)
        )

        self.chk_deskew = QCheckBox("Corrigir orientação (OSD) e inclinação (Auto-deskew)")
        self.chk_deskew.setChecked(True)
        layout.addWidget(self.chk_deskew)

        self.chk_blank = QCheckBox("Ignorar / remover páginas em branco detectadas")
        self.chk_blank.setChecked(False)
        layout.addWidget(self.chk_blank)

        self.chk_pdfa = QCheckBox("Compatibilidade PDF/A-2b (melhor esforço)")
        self.chk_pdfa.setChecked(True)
        layout.addWidget(self.chk_pdfa)

        self.chk_export_md = QCheckBox("Gerar também transcrição em Markdown (.md)")
        self.chk_export_md.setChecked(False)
        layout.addWidget(self.chk_export_md)

        # 5. Aceleração de Hardware
        layout.addWidget(QLabel("<b>Aceleração de Hardware:</b>"))
        self.combo_accel = QComboBox()
        # Impede que textos longos forcem largura excessiva na gaveta lateral
        self.combo_accel.setMinimumContentsLength(12)
        self.combo_accel.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_accel.addItem("Automático (GPU se disponível, senão CPU)", "auto")
        self.combo_accel.addItem("Somente CPU", "cpu")
        self.combo_accel.addItem("GPU (CUDA)", "gpu")
        layout.addWidget(self.combo_accel)

        # Desabilita VLM e Aceleração no modo rápido Tesseract
        self.combo_mode.currentIndexChanged.connect(self._on_mode_changed)

        # 6. Seletor de Destino
        self._init_output_selector(layout, ".pdf", "Arquivo PDF (*.pdf)", "_pesquisavel")

    def _on_mode_changed(self, index: int) -> None:
        """Desabilita opções de IA e aceleração quando o motor Rápido (Tesseract) for selecionado."""
        is_fast = (self.combo_mode.currentData() == "fast" or index == 1)
        self.chk_handwriting.setEnabled(not is_fast)
        self.combo_accel.setEnabled(not is_fast)
        if hasattr(self, "combo_model"):
            self.combo_model.setEnabled(not is_fast)
        if hasattr(self, "chk_thinking"):
            self.chk_thinking.setEnabled(not is_fast)

    def get_options(self) -> Dict[str, Any]:
        mode_val = self.combo_mode.currentData() or ("fast" if self.combo_mode.currentIndex() == 1 else ("accurate" if self.combo_mode.currentIndex() == 2 else "hybrid"))
        lang_val = self.combo_lang.currentData() or ("eng" if self.combo_lang.currentIndex() == 1 else "por")
        accel_val = self.combo_accel.currentData() or ("cpu" if self.combo_accel.currentIndex() == 1 else ("gpu" if self.combo_accel.currentIndex() == 2 else "auto"))
        force_ocr_bool = (self.combo_existing_text.currentData() is True) or (self.combo_existing_text.currentIndex() == 1) or self.chk_force_ocr.isChecked()
        model_val = self.combo_model.currentData() or settings.selected_model_path

        return {
            "page_scope": self.combo_page_scope.currentData() or "all",
            "page_range": self.pages_input.text().strip(),
            "export_only_selected_pages": self.chk_export_only_selected.isChecked(),
            "mode": mode_val,
            "lang": lang_val,
            "model_path": model_val,
            "thinking_mode": self.chk_thinking.isChecked(),
            "detect_handwriting": self.chk_handwriting.isChecked(),
            "force_ocr": force_ocr_bool,
            "auto_deskew": self.chk_deskew.isChecked(),
            "enable_osd": self.chk_deskew.isChecked(),
            "remove_blank": self.chk_blank.isChecked(),
            "pdfa": self.chk_pdfa.isChecked(),
            "pdfa_profile": "PDF/A-2b" if self.chk_pdfa.isChecked() else "Manter formato atual",
            "export_markdown": self.chk_export_md.isChecked(),
            "acceleration": accel_val,
            "output_path": self.output_path_edit.text().strip(),
        }

    def reset_options(self) -> None:
        self.combo_model.setCurrentIndex(0)
        self._on_vlm_model_changed(0)
        self.chk_thinking.setChecked(False)
        self.combo_page_scope.setCurrentIndex(0)
        self.pages_input.clear()
        self.chk_export_only_selected.setChecked(False)
        self.combo_mode.setCurrentIndex(0)
        self.combo_lang.setCurrentIndex(0)
        self.chk_handwriting.setChecked(True)
        self.combo_existing_text.setCurrentIndex(0)
        self.chk_force_ocr.setChecked(False)
        self.chk_deskew.setChecked(True)
        self.chk_blank.setChecked(False)
        self.chk_pdfa.setChecked(True)
        self.chk_export_md.setChecked(False)
        self.combo_accel.setCurrentIndex(0)
        self.output_path_edit.clear()
        self._on_mode_changed(0)


# 2. Tabelas para Excel
class TablesOptionsWidget(BaseToolOptionsWidget):
    """Opções de detecção e exportação tabular contábil."""
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # 1. Páginas para Extração
        layout.addWidget(QLabel("<b>Páginas para Extração:</b>"))
        self.combo_page_scope = QComboBox()
        self.combo_page_scope.setMinimumContentsLength(12)
        self.combo_page_scope.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_page_scope.addItem("Todas as páginas do documento", "all")
        self.combo_page_scope.addItem("Apenas a folha atual", "current")
        self.combo_page_scope.addItem("Páginas / Intervalo específico", "custom")
        layout.addWidget(self.combo_page_scope)

        self.pages_input = QLineEdit()
        self.pages_input.setObjectName("TablesPagesInput")
        self.pages_input.setPlaceholderText("Ex: 1-5, 8, 12-15 (ou deixe vazio p/ todas)")
        self.pages_input.setClearButtonEnabled(True)
        self.pages_input.setEnabled(False)
        layout.addWidget(self.pages_input)

        self.combo_page_scope.currentIndexChanged.connect(self._on_page_scope_changed)
        self.pages_input.textChanged.connect(self._on_pages_input_changed)

        # 2. Método de Detecção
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

        self._init_output_selector(layout, ".xlsx", "Planilha Excel (*.xlsx)", "_tabelas")

    def _on_page_scope_changed(self, index: int) -> None:
        is_custom = (self.combo_page_scope.currentData() == "custom" or index == 2)
        self.pages_input.setEnabled(is_custom)
        if not is_custom:
            self.pages_input.clear()

    def _on_pages_input_changed(self, text: str) -> None:
        if text.strip() and self.combo_page_scope.currentData() != "custom":
            self.combo_page_scope.setCurrentIndex(2)

    def get_options(self) -> Dict[str, Any]:
        return {
            "page_scope": self.combo_page_scope.currentData() or "all",
            "page_range": self.pages_input.text().strip(),
            "method": "lattice" if self.rb_lattice.isChecked() else "stream",
            "merge_spans": self.chk_spans.isChecked(),
            "convert_float": self.chk_float.isChecked(),
            "add_total_sum": self.chk_total_row.isChecked(),
            "output_path": self.output_path_edit.text().strip(),
        }

    def reset_options(self) -> None:
        self.combo_page_scope.setCurrentIndex(0)
        self.pages_input.clear()
        self.rb_lattice.setChecked(True)
        self.chk_spans.setChecked(True)
        self.chk_float.setChecked(True)
        self.chk_total_row.setChecked(True)
        self.output_path_edit.clear()


# 3. AuditNER
class NEROptionsWidget(BaseToolOptionsWidget):
    """Opções de extração de entidades processuais e fiscais."""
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
    """Formulário da IA Local Especialista (NuExtract3 / Qwen3-VL) com 8 Diretrizes CGM-Rio."""
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # 1. Status da IA Local + Seletor de Modelo (.gguf) + Thinking Mode no topo (visível sem rolagem)
        self._init_vlm_model_and_status(layout, include_fallback_note=False)

        self._init_page_selector(layout, "<b>Páginas para Transcrever:</b>", include_export_only_toggle=False)
        self.combo_scope = self.combo_page_scope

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

        self._init_output_selector(layout, ".md", "Documento Markdown (*.md)", "_transcricao")

    def get_options(self) -> Dict[str, Any]:
        active_codes = [c for c, chk in self.rule_checkboxes.items() if chk.isChecked()]
        scope_val = self.combo_page_scope.currentData() or "all"
        model_val = self.combo_model.currentData() or settings.selected_model_path
        return {
            "scope": scope_val,
            "page_scope": scope_val,
            "page_range": self.pages_input.text().strip(),
            "model_path": model_val,
            "active_rules": active_codes,
            "custom_prompt": self.prompt_edit.toPlainText().strip(),
            "thinking_mode": self.chk_thinking.isChecked(),
            "output_path": self.output_path_edit.text().strip(),
        }

    def reset_options(self) -> None:
        self.combo_model.setCurrentIndex(0)
        self._on_vlm_model_changed(0)
        self.chk_thinking.setChecked(False)
        self.combo_page_scope.setCurrentIndex(0)
        self.pages_input.clear()
        for code, chk in self.rule_checkboxes.items():
            chk.setChecked(self.rule_defaults.get(code, True))
        self.prompt_edit.clear()
        self.output_path_edit.clear()


def create_tool_options_widget(tool_id: str) -> BaseToolOptionsWidget:
    """Fábrica de formulários para as 4 ferramentas do novo escopo estrito."""
    factories = {
        "ocr": OCROptionsWidget,
        "tables": TablesOptionsWidget,
        "auditner": NEROptionsWidget,
        "local-ai": AIOptionsWidget,
    }
    widget_cls = factories.get(tool_id, BaseToolOptionsWidget)
    return widget_cls()
