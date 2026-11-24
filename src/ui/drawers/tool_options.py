"""
Formulários e parâmetros contextuais para as ferramentas essenciais do AuditPDF.
Novo escopo estrito: OCR Híbrido, Tabelas para Excel, AuditNER e IA Local.
AuditPDF - CGM-Rio.
"""
import html
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QCheckBox,
    QTextEdit, QRadioButton, QFrame, QLineEdit, QPushButton, QFileDialog,
    QButtonGroup, QMessageBox, QSizePolicy
)
from PySide6.QtCore import Qt, QSize, Signal

from src.config.constants import (
    get_available_vlm_models,
    get_model_display_name,
    resolve_model_path,
)
from src.config.settings import settings
from src.config.secrets import get_api_key
from src.engines.providers.api_provider import (
    DEFAULT_ENDPOINTS,
    ExternalAPIProvider,
    normalize_model_name,
    sanitize_error_message,
)
from src.ui.components.external_ai_consent import ExternalAIConsentModal
from src.ui.components.icon_provider import IconProvider
from src.db.repository import get_all_prompt_rules, toggle_prompt_rule
from src.engines.local_ai_engine import VLMSession, format_gpu_backend_label


class SegmentedButtonGroup(QFrame):
    """Controle segmentado estilo Bento conforme Image 1 e protótipo."""
    selection_changed = Signal(str)

    def __init__(self, options: List[Tuple[str, str]], active_key: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("SegmentedControl")
        self.setProperty("class", "segmented-control")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(3)

        self._buttons: Dict[str, QPushButton] = {}
        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)

        for label, key in options:
            btn = QPushButton(label, self)
            btn.setProperty("class", "segment-btn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self._button_group.addButton(btn)
            self._buttons[key] = btn
            btn.clicked.connect(lambda chk=False, k=key: self._on_btn_clicked(k))
            layout.addWidget(btn, stretch=1)

        if active_key in self._buttons:
            self._buttons[active_key].setChecked(True)
        elif options:
            self._buttons[options[0][1]].setChecked(True)

    def _on_btn_clicked(self, key: str) -> None:
        self.selection_changed.emit(key)

    def set_active(self, key: str) -> None:
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def get_active(self) -> str:
        for k, btn in self._buttons.items():
            if btn.isChecked():
                return k
        return ""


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
                lo = max(1, a)
                hi = min(total_pages, b)
                if lo <= hi:
                    selected_set.update(range(lo, hi + 1))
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

    def sync_from_settings(self) -> None:
        """Sincroniza os controles do formulário com as configurações e chaves salvas."""
        pass

    def _populate_model_combo(
        self,
        combo_model: QComboBox,
        selected_model: str,
        detected_models: Optional[List[str]] = None,
    ) -> None:
        """Popula combo editável de modelos externos preservando seleção atual."""
        combo_model.blockSignals(True)
        combo_model.clear()
        seen: List[str] = []
        for m in ([selected_model] + list(detected_models or [])):
            clean_m = (m or "").strip()
            if clean_m and clean_m not in seen:
                seen.append(clean_m)
                combo_model.addItem(clean_m, clean_m)
        if selected_model:
            idx = combo_model.findText(selected_model)
            if idx >= 0:
                combo_model.setCurrentIndex(idx)
            if combo_model.lineEdit() is not None:
                combo_model.lineEdit().setText(selected_model)
        combo_model.blockSignals(False)

    def _build_api_model_selector(
        self,
        api_layout: QVBoxLayout,
        label_html: str,
        saved_prov: str,
    ) -> Tuple[QComboBox, QLineEdit, QPushButton]:
        """Cria linha com combo editável de modelos + botão de auto-detecção via API."""
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(QLabel(label_html))

        combo = QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.setMinimumContentsLength(10)
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        raw_saved = (getattr(settings, "api_model_name", "gemini-2.5-flash") or "").strip()
        saved_model = "auto" if raw_saved.lower() == "auto" else normalize_model_name(saved_prov, raw_saved)
        self._populate_model_combo(combo, saved_model, getattr(settings, "api_detected_models", []))
        row.addWidget(combo, 1)

        btn_detect = QPushButton("Auto")
        btn_detect.setCursor(Qt.PointingHandCursor)
        btn_detect.setFixedWidth(48)
        btn_detect.setToolTip("Auto-detectar modelos disponíveis para esta chave de API")
        row.addWidget(btn_detect)

        api_layout.addLayout(row)
        return combo, combo.lineEdit(), btn_detect

    def _detect_models_for_combo(
        self,
        combo_provider: QComboBox,
        combo_model: QComboBox,
        txt_key: QLineEdit,
    ) -> None:
        """Consulta a API externa e atualiza o combo de modelos com os disponíveis na chave."""
        if bool(getattr(settings, "strict_offline_lock", True)):
            QMessageBox.warning(
                self,
                "Modo 100% Offline Ativo",
                "Desative a trava de modo 100% Offline nas Configurações antes de consultar provedores externos.",
            )
            return

        prov_type = combo_provider.currentData() or "gemini"
        api_key = txt_key.text().strip() or get_api_key(f"api_key_{prov_type}") or ""
        if not api_key and prov_type != "ollama":
            QMessageBox.warning(self, "Aviso", f"Informe a chave de API para detectar modelos de {prov_type.upper()}.")
            return
        saved_prov = getattr(settings, "api_provider_type", "gemini")
        base_url = settings.api_base_url if prov_type == saved_prov else None
        resolved_url = base_url or DEFAULT_ENDPOINTS.get(prov_type, "https://generativelanguage.googleapis.com")
        if not ExternalAIConsentModal.request_consent_if_needed(
            self,
            target_url=resolved_url,
            model_name="auto-detect",
            provider_type=prov_type,
        ):
            return
        try:
            from src.core.job_controller import run_in_background_responsive

            def _fetch_combo_models():
                prov_local = ExternalAPIProvider(
                    base_url=base_url,
                    model="auto",
                    api_key=api_key,
                    provider_type=prov_type,
                    timeout_seconds=15,
                )
                best_local = prov_local.auto_detect_model(force=True, probe=True)
                detected_local = prov_local.detected_models or ([best_local] if best_local else [])
                return prov_local, best_local, detected_local

            prov, best, detected = run_in_background_responsive(
                _fetch_combo_models,
                parent=self,
                disable_widgets=[combo_model, combo_provider],
            )
            if best and detected:
                self._populate_model_combo(combo_model, best, detected)
                settings.api_provider_type = prov_type
                settings.api_model_name = best
                settings.api_detected_models = detected
                settings.save()
                skipped_list = [k for k in prov.skipped_models.keys() if k.lower() != best.lower()]
                if skipped_list:
                    skipped_names = ", ".join(skipped_list[:4])
                    QMessageBox.information(
                        self,
                        "Melhor Modelo Selecionado",
                        f"Modelo operacional selecionado: {best}\n\n"
                        f"Ignorados por quota/alta demanda: {skipped_names}",
                    )
            elif detected:
                skipped_lower = {k.lower() for k in prov.skipped_models.keys()}
                non_skipped = [m for m in detected if m.lower() not in skipped_lower]
                fallback_model = (
                    (non_skipped[0] if non_skipped else None)
                    or prov._select_best_model(detected)
                    or detected[0]
                )
                self._populate_model_combo(combo_model, fallback_model, detected)
                settings.api_provider_type = prov_type
                settings.api_model_name = fallback_model
                settings.api_detected_models = detected
                settings.save()
                skipped_names = ", ".join(list(prov.skipped_models.keys())[:4]) if prov.skipped_models else "nenhum"
                QMessageBox.warning(
                    self,
                    "Modelos com Limitação",
                    f"Modelos listados ({len(detected)}), porém os modelos testados ({skipped_names}) "
                    f"falharam por quota, alta demanda ou timeout.\n\n"
                    f"Selecionado para tentativa: {fallback_model}",
                )
            else:
                QMessageBox.warning(self, "Aviso", "Nenhum modelo compatível foi retornado pela API.")
        except Exception as ex:
            safe_err = sanitize_error_message(str(ex), api_key)
            QMessageBox.warning(self, "Falha na Detecção", f"Não foi possível detectar modelos na API:\n{safe_err}")

    def _sync_api_controls(
        self,
        rb_local: QRadioButton,
        rb_api: QRadioButton,
        combo_provider: QComboBox,
        txt_model: QLineEdit,
        txt_key: QLineEdit,
        toggle_cb,
        combo_model: Optional[QComboBox] = None,
    ) -> None:
        """Sincroniza seletores de motor, provedor, modelo e chave com as configurações globais."""
        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        current_engine = "local" if is_locked else getattr(settings, "ai_engine_type", "local")
        rb_api.setVisible(not is_locked)
        rb_api.setEnabled(not is_locked)
        rb_api.setChecked(current_engine == "api")
        rb_local.setChecked(current_engine != "api")

        saved_prov = getattr(settings, "api_provider_type", "gemini")
        combo_provider.blockSignals(True)
        for i in range(combo_provider.count()):
            if combo_provider.itemData(i) == saved_prov:
                combo_provider.setCurrentIndex(i)
                break
        combo_provider.blockSignals(False)

        raw_saved = (getattr(settings, "api_model_name", "") or "").strip()
        saved_model = "auto" if raw_saved.lower() == "auto" else normalize_model_name(saved_prov, raw_saved)
        if combo_model is not None:
            self._populate_model_combo(combo_model, saved_model, getattr(settings, "api_detected_models", []))
        elif saved_model:
            txt_model.setText(saved_model)
        txt_key.setText(get_api_key(f"api_key_{saved_prov}") or "")
        toggle_cb()

    def _init_vlm_model_and_status(
        self,
        layout: QVBoxLayout,
        include_fallback_note: bool = True,
        default_thinking: bool = False,
    ) -> None:
        """
        Inicializa no topo do formulário o painel dinâmico de status da IA Local,
        o seletor de modelo GGUF descoberto em models/ e o checkbox de Thinking Mode.
        """
        self._vlm_include_fallback_note = include_fallback_note
        self._default_thinking = bool(default_thinking)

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

        layout.addWidget(QLabel("<b>Modelo de IA Local:</b>"))
        self.combo_model = QComboBox()
        self.combo_model.setMinimumContentsLength(12)
        self.combo_model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        available_models = get_available_vlm_models()
        if available_models:
            for label_txt, rel_path in available_models:
                self.combo_model.addItem(label_txt, rel_path)
            self.combo_model.setEnabled(True)
        else:
            self.combo_model.addItem("Nenhum modelo GGUF encontrado em models/", "")
            self.combo_model.setEnabled(False)

        # Seleciona o modelo salvo nas configurações (ou o primeiro descoberto)
        saved_model = (settings.selected_model_path or "").strip()
        selected_idx = 0
        for i in range(self.combo_model.count()):
            item_path = str(self.combo_model.itemData(i) or "")
            if saved_model and item_path and (
                item_path == saved_model
                or Path(item_path).name.lower() == Path(saved_model).name.lower()
            ):
                selected_idx = i
                break
        self.combo_model.setCurrentIndex(selected_idx)
        layout.addWidget(self.combo_model)

        self.chk_thinking = QCheckBox("Modo de Raciocínio Profundo (Thinking Mode — temp=0.6)")
        self.chk_thinking.setToolTip(
            "Habilita raciocínio deliberado passo a passo (thinking_mode=True, temperature=0.6). "
            "No OCR é desativado por padrão para máxima velocidade; ative apenas em manuscritos muito ilegíveis "
            "ou na ferramenta Transcrição com IA."
        )
        self.chk_thinking.setChecked(self._default_thinking)
        layout.addWidget(self.chk_thinking)

        self.combo_model.currentIndexChanged.connect(self._on_vlm_model_changed)
        self._refresh_vlm_status()

    def _on_vlm_model_changed(self, index: int) -> None:
        model_rel = self.combo_model.currentData() or ""
        if model_rel:
            settings.selected_model_path = str(model_rel)
            settings.vlm_model_variant = get_model_display_name(model_rel)
            settings.save()
        self._refresh_vlm_status()

    def _sync_vlm_model_combo(self) -> None:
        """Sincroniza o seletor de modelo VLM local com a pasta models/ e settings."""
        if not hasattr(self, "combo_model"):
            return
        self.combo_model.blockSignals(True)
        try:
            self.combo_model.clear()
            available_models = get_available_vlm_models()
            if available_models:
                for label_txt, rel_path in available_models:
                    self.combo_model.addItem(label_txt, rel_path)
                self.combo_model.setEnabled(True)
            else:
                self.combo_model.addItem("Nenhum modelo GGUF encontrado em models/", "")
                self.combo_model.setEnabled(False)

            saved_model = (settings.selected_model_path or "").strip()
            selected_idx = 0
            for i in range(self.combo_model.count()):
                item_path = str(self.combo_model.itemData(i) or "")
                if saved_model and item_path and (
                    item_path == saved_model
                    or Path(item_path).name.lower() == Path(saved_model).name.lower()
                ):
                    selected_idx = i
                    break
            self.combo_model.setCurrentIndex(selected_idx)
        finally:
            self.combo_model.blockSignals(False)

    def _refresh_vlm_status(self) -> None:
        if not hasattr(self, "lbl_status"):
            return
        model_rel = (
            self.combo_model.currentData()
            if hasattr(self, "combo_model")
            else settings.selected_model_path
        ) or settings.selected_model_path or ""
        model_name = html.escape(str(get_model_display_name(model_rel)))
        accel_pref = (
            self.combo_accel.currentData()
            if hasattr(self, "combo_accel") and self.combo_accel.currentData()
            else getattr(settings, "vlm_acceleration", "auto")
        ) or "auto"
        try:
            avail = VLMSession.check_availability(
                model_path=resolve_model_path(model_rel),
                acceleration=str(accel_pref),
            )
            if avail.get("available", False):
                eff_dev = avail.get("effective_device")
                accel_mode = avail.get("acceleration", accel_pref)
                gpu_name = str(avail.get("gpu_name", "") or "").strip()
                offload_mode = str(avail.get("offload_mode", "") or "")
                if eff_dev == "gpu" or (eff_dev is None and avail.get("gpu_supported") and accel_mode != "cpu"):
                    backend_lbl = format_gpu_backend_label(avail.get("gpu_backend"))
                    mode_lbl = "offload adaptativo" if offload_mode == "partial" else f"{backend_lbl} acelerado"
                    raw_gpu_txt = f"GPU {gpu_name} ({mode_lbl})" if gpu_name else f"GPU detectada ({mode_lbl})"
                elif accel_mode == "cpu":
                    raw_gpu_txt = "Somente CPU"
                elif avail.get("binary_missing_gpu_support") and gpu_name:
                    raw_gpu_txt = f"CPU (GPU {gpu_name} detectada, porém backend atual é CPU-only)"
                else:
                    raw_gpu_txt = "Apenas CPU (sem GPU dedicada)"
                gpu_txt = html.escape(raw_gpu_txt)
                ram_txt = html.escape(f"{avail.get('free_ram_mb', 0):.0f} MB livres")
                status_text = (
                    f"<b>Status da IA Local ({model_name}):</b> Pronto para inferência.<br/>"
                    f"RAM livre: {ram_txt} | Aceleração: {gpu_txt}"
                )
            else:
                reason = html.escape(str(avail.get("reason", "Modelo ou dependências não localizados")))
                ram_txt = html.escape(f"{avail.get('free_ram_mb', 0):.0f} MB livres")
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
            safe_err = html.escape(str(e))
            status_text = f"<b>Status da IA Local ({model_name}):</b> Não foi possível verificar ({safe_err})."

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

        self.btn_browse_output = QPushButton("")
        self.btn_browse_output.setObjectName("BtnBrowseOutput")
        self.btn_browse_output.setProperty("class", "btn-icon-folder")
        self.btn_browse_output.setIcon(IconProvider.get_icon("folder-open", color="#3d5a80", size=16))
        self.btn_browse_output.setIconSize(QSize(16, 16))
        self.btn_browse_output.setFixedSize(36, 36)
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


# 1. OCR & PDF/A Híbrido com IA Local ou API Externa
class OCROptionsWidget(BaseToolOptionsWidget):
    """
    Formulário do pipeline unificado de OCR e geração de PDF/A pesquisável.
    Integra seleção de motor (Híbrido IA / Rápido Tesseract / Máxima Precisão VLM),
    opção entre IA Local (NuExtract3/Qwen) ou API Externa (Gemini/GPT/Claude),
    seletor de modelo VLM, Thinking Mode e opções de pós-processamento.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # 0. Seletor de Motor de IA do OCR Híbrido
        layout.addWidget(QLabel("<b>Motor de IA para Trechos Complexos (OCR):</b>"))
        engine_row = QVBoxLayout()
        engine_row.setSpacing(4)
        self.ocr_engine_group = QButtonGroup(self)
        self.rb_ocr_engine_local = QRadioButton("IA Local (100% Offline)")
        self.rb_ocr_engine_api = QRadioButton("API Externa (Gemini/GPT/Claude)")
        self.ocr_engine_group.addButton(self.rb_ocr_engine_local)
        self.ocr_engine_group.addButton(self.rb_ocr_engine_api)

        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        current_engine = "local" if is_locked else getattr(settings, "ai_engine_type", "local")
        self.rb_ocr_engine_api.setVisible(not is_locked)
        self.rb_ocr_engine_api.setEnabled(not is_locked)
        if current_engine == "api":
            self.rb_ocr_engine_api.setChecked(True)
        else:
            self.rb_ocr_engine_local.setChecked(True)

        engine_row.addWidget(self.rb_ocr_engine_local)
        engine_row.addWidget(self.rb_ocr_engine_api)
        layout.addLayout(engine_row)

        # Container Local: Status + Modelo GGUF + Thinking Mode
        self.ocr_local_box = QWidget(self)
        self.ocr_local_box.setObjectName("OcrLocalBox")
        local_layout = QVBoxLayout(self.ocr_local_box)
        local_layout.setContentsMargins(0, 0, 0, 0)
        local_layout.setSpacing(6)
        self._init_vlm_model_and_status(local_layout, include_fallback_note=True, default_thinking=False)
        layout.addWidget(self.ocr_local_box)

        # Container API Externa: Provedor + Modelo
        self.ocr_api_box = QWidget(self)
        self.ocr_api_box.setObjectName("OcrApiBox")
        api_layout = QVBoxLayout(self.ocr_api_box)
        api_layout.setContentsMargins(0, 2, 0, 2)
        api_layout.setSpacing(6)

        ocr_prov_row = QHBoxLayout()
        ocr_prov_row.addWidget(QLabel("<b>Provedor do OCR:</b>"))
        self.combo_ocr_provider = QComboBox()
        self.combo_ocr_provider.addItem("Google Gemini (Recomendado)", "gemini")
        self.combo_ocr_provider.addItem("OpenAI (GPT-4o)", "openai")
        self.combo_ocr_provider.addItem("Anthropic (Claude 3.5)", "anthropic")
        self.combo_ocr_provider.addItem("Ollama Local (vLLM)", "ollama")
        self.combo_ocr_provider.addItem("Personalizado", "custom")

        saved_prov = getattr(settings, "api_provider_type", "gemini")
        for i in range(self.combo_ocr_provider.count()):
            if self.combo_ocr_provider.itemData(i) == saved_prov:
                self.combo_ocr_provider.setCurrentIndex(i)
                break
        ocr_prov_row.addWidget(self.combo_ocr_provider)
        api_layout.addLayout(ocr_prov_row)

        self.combo_ocr_model, self.txt_ocr_model, self.btn_ocr_detect_model = self._build_api_model_selector(
            api_layout, "<b>Modelo de Visão:</b>", saved_prov
        )

        ocr_key_row = QHBoxLayout()
        ocr_key_row.addWidget(QLabel("<b>Chave de API:</b>"))
        self.txt_ocr_api_key = QLineEdit()
        self.txt_ocr_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_ocr_api_key.setPlaceholderText("Cole sua chave aqui (salva de forma criptografada)")
        self.txt_ocr_api_key.setClearButtonEnabled(True)
        self.txt_ocr_api_key.setText(get_api_key(f"api_key_{saved_prov}") or "")
        ocr_key_row.addWidget(self.txt_ocr_api_key)
        api_layout.addLayout(ocr_key_row)

        self.lbl_ocr_api_privacy = QLabel(
            "⚠️ <b>Aviso:</b> Blocos degradados e manuscritos serão enviados para a API externa configurada via internet."
        )
        self.lbl_ocr_api_privacy.setObjectName("ApiPrivacyWarning")
        self.lbl_ocr_api_privacy.setWordWrap(True)
        api_layout.addWidget(self.lbl_ocr_api_privacy)

        layout.addWidget(self.ocr_api_box)

        self.rb_ocr_engine_local.toggled.connect(self._on_ocr_engine_toggled)
        self.combo_ocr_provider.currentIndexChanged.connect(self._on_ocr_provider_changed)
        self.btn_ocr_detect_model.clicked.connect(
            lambda: self._detect_models_for_combo(self.combo_ocr_provider, self.combo_ocr_model, self.txt_ocr_api_key)
        )
        self._on_ocr_engine_toggled()

        # Seletor de Páginas
        self._init_page_selector(layout, "<b>Páginas a Processar:</b>", include_export_only_toggle=True)
        if hasattr(self, "chk_export_only_selected"):
            self.chk_export_only_selected.setVisible(False)

        # 2. Motor de Reconhecimento (Segmented Control estilo Bento conforme Image 1)
        layout.addWidget(QLabel("<b>Motor de Reconhecimento:</b>"))
        self.seg_mode = SegmentedButtonGroup(
            [("Híbrido (IA)", "hybrid"), ("Rápido", "fast"), ("Precisão", "accurate")],
            active_key="hybrid",
            parent=self
        )
        layout.addWidget(self.seg_mode)

        self.combo_mode = QComboBox()
        self.combo_mode.setMinimumContentsLength(12)
        self.combo_mode.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_mode.addItem("Híbrido IA (Recomendado — Tesseract + VLM)", "hybrid")
        self.combo_mode.addItem("Rápido (Somente Tesseract)", "fast")
        self.combo_mode.addItem("Máxima Precisão (IA em todos os blocos)", "accurate")
        self.combo_mode.setVisible(False)
        layout.addWidget(self.combo_mode)

        self.seg_mode.selection_changed.connect(self._on_seg_mode_selected)
        self.combo_mode.currentIndexChanged.connect(self._on_mode_combo_changed)

        # 3. Idioma do Documento
        layout.addWidget(QLabel("<b>Idioma do Documento:</b>"))
        self.combo_lang = QComboBox()
        self.combo_lang.setMinimumContentsLength(12)
        self.combo_lang.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_lang.addItem("Português (Brasil)", "por")
        self.combo_lang.addItem("Inglês", "eng")
        layout.addWidget(self.combo_lang)

        # 4. Checkboxes principais (exatamente conforme Image 1)
        self.chk_handwriting = QCheckBox("Detectar manuscritos, carimbos e assinaturas")
        self.chk_handwriting.setChecked(True)
        layout.addWidget(self.chk_handwriting)

        self.chk_deskew = QCheckBox("Corrigir inclinação e rotação (Auto-deskew)")
        self.chk_deskew.setChecked(True)
        layout.addWidget(self.chk_deskew)

        self.chk_pdfa = QCheckBox("Compatibilidade estrita PDF/A-2b (Lossless)")
        self.chk_pdfa.setChecked(True)
        layout.addWidget(self.chk_pdfa)

        # Controles mantidos para compatibilidade com a pipeline e testes, mas ocultos conforme Image 1
        self.combo_existing_text = QComboBox()
        self.combo_existing_text.addItem("Manter texto existente", False)
        self.combo_existing_text.addItem("Refazer OCR (substituir camada invisível)", True)
        self.combo_existing_text.setVisible(False)

        self.chk_force_ocr = QCheckBox("Refazer OCR (substituir camada invisível)")
        self.chk_force_ocr.setVisible(False)

        self.chk_blank = QCheckBox("Ignorar / remover páginas em branco detectadas")
        self.chk_blank.setChecked(False)
        self.chk_blank.setVisible(False)

        self.chk_export_md = QCheckBox("Gerar também transcrição em Markdown (.md)")
        self.chk_export_md.setChecked(False)
        self.chk_export_md.setVisible(False)

        self.combo_accel = QComboBox()
        self.combo_accel.addItem("Automático (GPU se disponível, senão CPU)", "auto")
        self.combo_accel.addItem("Somente CPU", "cpu")
        self.combo_accel.addItem("GPU (Vulkan / CUDA)", "gpu")
        saved_accel = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
        accel_idx = self.combo_accel.findData(saved_accel)
        if accel_idx >= 0:
            self.combo_accel.setCurrentIndex(accel_idx)
        self.combo_accel.setVisible(False)

        # 5. Seletor de Destino
        self._init_output_selector(layout, ".pdf", "Arquivo PDF (*.pdf)", "_pesquisavel")

    def _on_ocr_engine_toggled(self) -> None:
        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        if is_locked and self.rb_ocr_engine_api.isChecked():
            self.rb_ocr_engine_local.setChecked(True)
        is_api = (not is_locked) and self.rb_ocr_engine_api.isChecked()
        self.ocr_local_box.setVisible(not is_api)
        self.ocr_api_box.setVisible(is_api)

    def sync_from_settings(self) -> None:
        self._sync_api_controls(
            self.rb_ocr_engine_local,
            self.rb_ocr_engine_api,
            self.combo_ocr_provider,
            self.txt_ocr_model,
            self.txt_ocr_api_key,
            self._on_ocr_engine_toggled,
            combo_model=self.combo_ocr_model,
        )
        self._sync_vlm_model_combo()
        if hasattr(self, "combo_accel"):
            saved_accel = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
            accel_idx = self.combo_accel.findData(saved_accel)
            self.combo_accel.setCurrentIndex(accel_idx if accel_idx >= 0 else 0)
        self._refresh_vlm_status()

    def _on_ocr_provider_changed(self, index: int) -> None:
        prov = self.combo_ocr_provider.currentData()
        defaults = {
            "gemini": "gemini-2.5-flash",
            "openai": "gpt-4o-mini",
            "anthropic": "claude-3-5-sonnet-20241022",
            "ollama": "llama3.2-vision",
            "custom": "gpt-4o-mini",
        }
        if prov in defaults:
            self._populate_model_combo(self.combo_ocr_model, defaults[prov], [])
        if hasattr(self, "txt_ocr_api_key"):
            saved_key = get_api_key(f"api_key_{prov}") or ""
            self.txt_ocr_api_key.setText(saved_key)

    def _on_seg_mode_selected(self, key: str) -> None:
        idx_map = {"hybrid": 0, "fast": 1, "accurate": 2}
        idx = idx_map.get(key, 0)
        if self.combo_mode.currentIndex() != idx:
            self.combo_mode.setCurrentIndex(idx)

    def _on_mode_combo_changed(self, index: int) -> None:
        key_map = {0: "hybrid", 1: "fast", 2: "accurate"}
        self.seg_mode.set_active(key_map.get(index, "hybrid"))
        self._on_mode_changed(index)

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

        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        is_api = (not is_locked) and self.rb_ocr_engine_api.isChecked()
        prov = self.combo_ocr_provider.currentData() if is_api else "local"
        raw_ocr_model = self.txt_ocr_model.text().strip()
        if not is_api:
            api_model = ""
        elif not raw_ocr_model or raw_ocr_model.lower() == "auto":
            api_model = "auto"
        else:
            api_model = normalize_model_name(prov, raw_ocr_model)
        api_key = self.txt_ocr_api_key.text().strip() if (is_api and hasattr(self, "txt_ocr_api_key")) else ""

        return {
            "page_scope": self.combo_page_scope.currentData() or "all",
            "page_range": self.pages_input.text().strip(),
            "export_only_selected_pages": self.chk_export_only_selected.isChecked() if hasattr(self, "chk_export_only_selected") else False,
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
            "ai_engine": "api" if is_api else "local",
            "api_provider": prov,
            "api_model": api_model,
            "api_key": api_key,
        }

    def reset_options(self) -> None:
        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        self.rb_ocr_engine_api.setVisible(not is_locked)
        self.rb_ocr_engine_api.setEnabled(not is_locked)
        self.rb_ocr_engine_local.setChecked(True)
        self._on_ocr_engine_toggled()
        self.combo_model.setCurrentIndex(0)
        self._on_vlm_model_changed(0)
        self.chk_thinking.setChecked(False)
        self.combo_page_scope.setCurrentIndex(0)
        self.pages_input.clear()
        self.chk_export_only_selected.setChecked(False)
        self.combo_mode.setCurrentIndex(0)
        self.seg_mode.set_active("hybrid")
        self.combo_lang.setCurrentIndex(0)
        self.chk_handwriting.setChecked(True)
        self.combo_existing_text.setCurrentIndex(0)
        self.chk_force_ocr.setChecked(False)
        self.chk_deskew.setChecked(True)
        self.chk_blank.setChecked(False)
        self.chk_pdfa.setChecked(True)
        self.chk_export_md.setChecked(False)
        saved_accel = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
        accel_idx = self.combo_accel.findData(saved_accel)
        self.combo_accel.setCurrentIndex(accel_idx if accel_idx >= 0 else 0)
        self.output_path_edit.clear()
        self._on_mode_changed(0)
        self._refresh_vlm_status()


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
        self.seg_method = SegmentedButtonGroup(
            [("Grade (Lattice)", "lattice"), ("Aberta (Stream)", "stream")],
            active_key="lattice",
            parent=self,
        )
        layout.addWidget(self.seg_method)

        # Rádios mantidos para compatibilidade com testes e lógica legada
        self.rb_lattice = QRadioButton("Grade (Lattice)")
        self.rb_lattice.setChecked(True)
        self.rb_lattice.setVisible(False)
        self.rb_stream = QRadioButton("Aberta (Stream)")
        self.rb_stream.setVisible(False)
        layout.addWidget(self.rb_lattice)
        layout.addWidget(self.rb_stream)

        self.seg_method.selection_changed.connect(self._on_method_seg_changed)
        self.rb_lattice.toggled.connect(self._on_radio_lattice_toggled)

        self.chk_float = QCheckBox("Converter moeda BRL em float IEEE-754 (=SOMA())")
        self.chk_float.setChecked(True)
        layout.addWidget(self.chk_float)

        self.chk_total_row = QCheckBox("Inserir linha de Total Geral ao final")
        self.chk_total_row.setChecked(True)
        layout.addWidget(self.chk_total_row)

        self.chk_spans = QCheckBox("Mesclar células idênticas e spans detectados")
        self.chk_spans.setChecked(True)
        layout.addWidget(self.chk_spans)

        self._init_output_selector(layout, ".xlsx", "Planilha Excel (*.xlsx)", "_tabelas")

    def _on_method_seg_changed(self, key: str) -> None:
        if key == "lattice":
            self.rb_lattice.setChecked(True)
        else:
            self.rb_stream.setChecked(True)

    def _on_radio_lattice_toggled(self, checked: bool) -> None:
        self.seg_method.set_active("lattice" if checked else "stream")

    def _on_page_scope_changed(self, index: int) -> None:
        is_custom = (self.combo_page_scope.currentData() == "custom" or index == 2)
        self.pages_input.setEnabled(is_custom)
        if not is_custom:
            self.pages_input.clear()

    def _on_pages_input_changed(self, text: str) -> None:
        if text.strip() and self.combo_page_scope.currentData() != "custom":
            self.combo_page_scope.setCurrentIndex(2)

    def get_options(self) -> Dict[str, Any]:
        method_val = self.seg_method.get_active() or ("lattice" if self.rb_lattice.isChecked() else "stream")
        return {
            "page_scope": self.combo_page_scope.currentData() or "all",
            "page_range": self.pages_input.text().strip(),
            "method": method_val,
            "merge_spans": self.chk_spans.isChecked(),
            "convert_float": self.chk_float.isChecked(),
            "add_total_sum": self.chk_total_row.isChecked(),
            "output_path": self.output_path_edit.text().strip(),
        }

    def reset_options(self) -> None:
        self.combo_page_scope.setCurrentIndex(0)
        self.pages_input.clear()
        self.seg_method.set_active("lattice")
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
        self.chk_cpf = QCheckBox("CPFs (Padrão Receita Federal)")
        self.chk_cpf.setChecked(True)
        layout.addWidget(self.chk_cpf)

        self.chk_cnpj = QCheckBox("CNPJs Institucionais e Fornecedores")
        self.chk_cnpj.setChecked(True)
        layout.addWidget(self.chk_cnpj)

        self.chk_valor = QCheckBox("Valores Monetários em Reais (R$)")
        self.chk_valor.setChecked(True)
        layout.addWidget(self.chk_valor)

        self.chk_data = QCheckBox("Datas Processuais (Numéricas e por Extenso)")
        self.chk_data.setChecked(True)
        layout.addWidget(self.chk_data)

        self.chk_processo = QCheckBox("Processos Administrativos / SEI-Rio")
        self.chk_processo.setChecked(False)
        layout.addWidget(self.chk_processo)

        self.chk_lgpd_extra = QCheckBox("Dados Pessoais LGPD (Nomes, E-mail, Telefone)")
        self.chk_lgpd_extra.setChecked(False)
        layout.addWidget(self.chk_lgpd_extra)

        layout.addWidget(QLabel("<b>Validação e Saída:</b>"))
        self.chk_strict_mod11 = QCheckBox("Exigir dígito verificador Módulo 11 estrito")
        self.chk_strict_mod11.setToolTip(
            "Quando desmarcado, também destaca CPFs/CNPJs simulados ou com erro de dígito no OCR."
        )
        self.chk_strict_mod11.setChecked(False)
        layout.addWidget(self.chk_strict_mod11)

        self.chk_export_xlsx = QCheckBox("Exportar relatório de entidades em Excel (.xlsx)")
        self.chk_export_xlsx.setChecked(False)
        layout.addWidget(self.chk_export_xlsx)

        self.chk_redact_pdf = QCheckBox("Gerar cópia do PDF com Tarjamento Digital LGPD")
        self.chk_redact_pdf.setChecked(False)
        layout.addWidget(self.chk_redact_pdf)

    def get_options(self) -> Dict[str, Any]:
        return {
            "scan_cpf": self.chk_cpf.isChecked(),
            "scan_cnpj": self.chk_cnpj.isChecked(),
            "scan_valor": self.chk_valor.isChecked(),
            "scan_data": self.chk_data.isChecked(),
            "scan_processo": self.chk_processo.isChecked(),
            "scan_lgpd_extra": self.chk_lgpd_extra.isChecked(),
            "strict_mod11": self.chk_strict_mod11.isChecked(),
            "export_xlsx": self.chk_export_xlsx.isChecked(),
            "redact_pdf": self.chk_redact_pdf.isChecked(),
        }

    def reset_options(self) -> None:
        self.chk_cpf.setChecked(True)
        self.chk_cnpj.setChecked(True)
        self.chk_valor.setChecked(True)
        self.chk_data.setChecked(True)
        self.chk_processo.setChecked(False)
        self.chk_lgpd_extra.setChecked(False)
        self.chk_strict_mod11.setChecked(False)
        self.chk_export_xlsx.setChecked(False)
        self.chk_redact_pdf.setChecked(False)


# 4. IA (Local e API Externa)
class AIOptionsWidget(BaseToolOptionsWidget):
    """Formulário da IA Especialista (Local NuExtract3/Qwen ou API Externa Gemini/GPT/Claude) com 8 Diretrizes CGM-Rio."""
    open_settings_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # 0. Seletor de Motor de IA (Local vs API Externa)
        layout.addWidget(QLabel("<b>Motor de Inteligência Artificial:</b>"))
        engine_row = QVBoxLayout()
        engine_row.setSpacing(4)
        self.engine_group = QButtonGroup(self)
        self.rb_engine_local = QRadioButton("IA Local (100% Offline)")
        self.rb_engine_api = QRadioButton("API Externa (Nuvem / Servidor)")
        self.engine_group.addButton(self.rb_engine_local)
        self.engine_group.addButton(self.rb_engine_api)

        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        current_engine = "local" if is_locked else getattr(settings, "ai_engine_type", "local")
        self.rb_engine_api.setVisible(not is_locked)
        self.rb_engine_api.setEnabled(not is_locked)
        if current_engine == "api":
            self.rb_engine_api.setChecked(True)
        else:
            self.rb_engine_local.setChecked(True)

        engine_row.addWidget(self.rb_engine_local)
        engine_row.addWidget(self.rb_engine_api)
        layout.addLayout(engine_row)

        # Container 1: IA Local (Status + Modelo .gguf + Thinking Mode)
        self.local_box = QWidget(self)
        self.local_box.setObjectName("AiLocalBox")
        local_layout = QVBoxLayout(self.local_box)
        local_layout.setContentsMargins(0, 0, 0, 0)
        local_layout.setSpacing(6)
        self._init_vlm_model_and_status(local_layout, include_fallback_note=False, default_thinking=True)
        layout.addWidget(self.local_box)

        # Container 2: API Externa (Provedores Gemini, GPT, Claude)
        self.api_box = QWidget(self)
        self.api_box.setObjectName("AiApiBox")
        api_layout = QVBoxLayout(self.api_box)
        api_layout.setContentsMargins(0, 4, 0, 4)
        api_layout.setSpacing(6)

        api_prov_row = QHBoxLayout()
        api_prov_row.addWidget(QLabel("<b>Provedor de Nuvem:</b>"))
        self.combo_tool_provider = QComboBox()
        self.combo_tool_provider.addItem("Google Gemini (Recomendado)", "gemini")
        self.combo_tool_provider.addItem("OpenAI (GPT-4o)", "openai")
        self.combo_tool_provider.addItem("Anthropic (Claude 3.5)", "anthropic")
        self.combo_tool_provider.addItem("Ollama Local (vLLM)", "ollama")
        self.combo_tool_provider.addItem("Personalizado", "custom")

        saved_prov = getattr(settings, "api_provider_type", "gemini")
        for i in range(self.combo_tool_provider.count()):
            if self.combo_tool_provider.itemData(i) == saved_prov:
                self.combo_tool_provider.setCurrentIndex(i)
                break
        api_prov_row.addWidget(self.combo_tool_provider)
        api_layout.addLayout(api_prov_row)

        self.combo_tool_model, self.txt_tool_model, self.btn_tool_detect_model = self._build_api_model_selector(
            api_layout, "<b>Modelo Remoto:</b>", saved_prov
        )

        api_key_row = QHBoxLayout()
        api_key_row.addWidget(QLabel("<b>Chave de API:</b>"))
        self.txt_tool_api_key = QLineEdit()
        self.txt_tool_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_tool_api_key.setPlaceholderText("Cole sua chave aqui (salva de forma criptografada)")
        self.txt_tool_api_key.setClearButtonEnabled(True)
        self.txt_tool_api_key.setText(get_api_key(f"api_key_{saved_prov}") or "")
        api_key_row.addWidget(self.txt_tool_api_key)
        api_layout.addLayout(api_key_row)

        self.lbl_api_privacy = QLabel(
            "⚠️ <b>Aviso de Soberania:</b> As páginas selecionadas serão enviadas via internet "
            "para o provedor externo configurado. Requer consentimento na execução."
        )
        self.lbl_api_privacy.setObjectName("ApiPrivacyWarning")
        self.lbl_api_privacy.setWordWrap(True)
        api_layout.addWidget(self.lbl_api_privacy)

        layout.addWidget(self.api_box)

        # Alternância entre Local e API
        self.rb_engine_local.toggled.connect(self._on_engine_toggled)
        self.combo_tool_provider.currentIndexChanged.connect(self._on_tool_provider_changed)
        self.btn_tool_detect_model.clicked.connect(
            lambda: self._detect_models_for_combo(self.combo_tool_provider, self.combo_tool_model, self.txt_tool_api_key)
        )
        self._on_engine_toggled()

        # 2. Seleção de Páginas
        self._init_page_selector(layout, "<b>Páginas para Transcrever:</b>", include_export_only_toggle=False)
        self.combo_scope = self.combo_page_scope

        # 2b. Idioma do Documento (garante preservação estrita do idioma pela IA)
        layout.addWidget(QLabel("<b>Idioma do Documento:</b>"))
        self.combo_lang = QComboBox()
        self.combo_lang.setMinimumContentsLength(12)
        self.combo_lang.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_lang.addItem("Português (Brasil)", "por")
        self.combo_lang.addItem("Inglês", "eng")
        saved_lang = getattr(settings, "ocr_language", "por") or "por"
        self.combo_lang.setCurrentIndex(1 if saved_lang == "eng" else 0)
        layout.addWidget(self.combo_lang)

        # 3. Diretrizes Institucionais CGM-Rio
        layout.addWidget(QLabel("<b>Diretrizes Institucionais CGM-Rio (8 Regras):</b>"))
        self.rule_checkboxes = {}
        self.rule_defaults = {}
        rules = get_all_prompt_rules()
        for r in rules:
            chk = QCheckBox(r["title"])
            chk.setToolTip(r.get("description", ""))
            is_act = bool(r["is_active"])
            chk.setChecked(is_act)
            rule_id = r["id"]
            chk.toggled.connect(lambda checked, rid=rule_id: toggle_prompt_rule(rid, checked))
            layout.addWidget(chk)
            self.rule_checkboxes[r["code"]] = chk
            self.rule_defaults[r["code"]] = is_act

        # 4. Prompt Customizado
        layout.addWidget(QLabel("<b>Prompt Customizado:</b>"))
        self.prompt_edit = QTextEdit()
        self.prompt_edit.setMinimumHeight(68)
        self.prompt_edit.setMaximumHeight(96)
        self.prompt_edit.setPlaceholderText("Ex: Extraia assinaturas dos fiscais e carimbos de protocolo...")
        layout.addWidget(self.prompt_edit)

        # 5. Destino de Saída
        self._init_output_selector(layout, ".md", "Documento Markdown (*.md)", "_transcricao")

    def _on_engine_toggled(self) -> None:
        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        if is_locked and self.rb_engine_api.isChecked():
            self.rb_engine_local.setChecked(True)
        is_api = (not is_locked) and self.rb_engine_api.isChecked()
        self.local_box.setVisible(not is_api)
        self.api_box.setVisible(is_api)

    def sync_from_settings(self) -> None:
        self._sync_api_controls(
            self.rb_engine_local,
            self.rb_engine_api,
            self.combo_tool_provider,
            self.txt_tool_model,
            self.txt_tool_api_key,
            self._on_engine_toggled,
            combo_model=self.combo_tool_model,
        )
        self._sync_vlm_model_combo()
        self._refresh_vlm_status()

    def _on_tool_provider_changed(self, index: int) -> None:
        prov = self.combo_tool_provider.currentData()
        defaults = {
            "gemini": "gemini-2.5-flash",
            "openai": "gpt-4o-mini",
            "anthropic": "claude-3-5-sonnet-20241022",
            "ollama": "llama3.2-vision",
            "custom": "gpt-4o-mini",
        }
        if prov in defaults:
            self._populate_model_combo(self.combo_tool_model, defaults[prov], [])
        if hasattr(self, "txt_tool_api_key"):
            saved_key = get_api_key(f"api_key_{prov}") or ""
            self.txt_tool_api_key.setText(saved_key)

    def get_options(self) -> Dict[str, Any]:
        active_codes = [c for c, chk in self.rule_checkboxes.items() if chk.isChecked()]
        scope_val = self.combo_page_scope.currentData() or "all"
        model_val = self.combo_model.currentData() or settings.selected_model_path
        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        is_api = (not is_locked) and self.rb_engine_api.isChecked()
        prov = self.combo_tool_provider.currentData() if is_api else "local"
        raw_tool_model = self.txt_tool_model.text().strip()
        if not is_api:
            api_model = ""
        elif not raw_tool_model or raw_tool_model.lower() == "auto":
            api_model = "auto"
        else:
            api_model = normalize_model_name(prov, raw_tool_model)
        api_key = self.txt_tool_api_key.text().strip() if (is_api and hasattr(self, "txt_tool_api_key")) else ""

        return {
            "scope": scope_val,
            "page_scope": scope_val,
            "page_range": self.pages_input.text().strip(),
            "ai_engine": "api" if is_api else "local",
            "model_path": model_val,
            "api_provider": prov,
            "api_model": api_model,
            "api_key": api_key,
            "active_rules": active_codes,
            "custom_prompt": self.prompt_edit.toPlainText().strip(),
            "lang": self.combo_lang.currentData() or ("eng" if self.combo_lang.currentIndex() == 1 else "por"),
            "thinking_mode": self.chk_thinking.isChecked() if hasattr(self, "chk_thinking") else False,
            "acceleration": getattr(settings, "vlm_acceleration", "auto") or "auto",
            "output_path": self.output_path_edit.text().strip(),
        }

    def reset_options(self) -> None:
        is_locked = bool(getattr(settings, "strict_offline_lock", True))
        default_engine = "local" if is_locked else getattr(settings, "ai_engine_type", "local")
        self.rb_engine_api.setVisible(not is_locked)
        self.rb_engine_api.setEnabled(not is_locked)
        if default_engine == "api":
            self.rb_engine_api.setChecked(True)
        else:
            self.rb_engine_local.setChecked(True)
        self._on_engine_toggled()
        self.combo_model.setCurrentIndex(0)
        self._on_vlm_model_changed(0)
        if hasattr(self, "chk_thinking"):
            self.chk_thinking.setChecked(False)
        self.combo_page_scope.setCurrentIndex(0)
        self.pages_input.clear()
        if hasattr(self, "combo_lang"):
            self.combo_lang.setCurrentIndex(0)
        if hasattr(self, "txt_tool_api_key"):
            self.txt_tool_api_key.clear()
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
