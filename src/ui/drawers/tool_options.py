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
Formulários e parâmetros contextuais para as ferramentas essenciais do AuditPDF.
Escopo oficial: OCR Híbrido, AuditNER & LGPD e Transcrição com IA.
AuditPDF - CGM-Rio.
"""
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.config.constants import (
    get_available_vlm_models,
    get_model_display_name,
)
from src.config.secrets import get_api_key
from src.config.settings import settings
from src.db.repository import get_all_prompt_rules, toggle_prompt_rule
from src.engines.providers.api_provider import (
    DEFAULT_ENDPOINTS,
    DEFAULT_MODELS,
    ExternalAPIProvider,
    normalize_model_name,
    sanitize_error_message,
)
from src.ui.components.external_ai_consent import ExternalAIConsentModal
from src.ui.components.icon_provider import IconProvider
from src.ui.theme import get_token
from src.utils.formatters import PII_ENTITY_TYPES, mask_pii_value


class SegmentedButtonGroup(QFrame):
    """Controle segmentado estilo Bento conforme Image 1 e protótipo."""
    selection_changed = Signal(str)

    def __init__(
        self,
        options: list[tuple[str, str]],
        active_key: str = "",
        parent: Optional[QWidget] = None,
        tooltips: Optional[dict[str, str]] = None,
    ):
        super().__init__(parent)
        self.setObjectName("SegmentedControl")
        self.setProperty("class", "segmented-control")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(3)

        self._buttons: dict[str, QPushButton] = {}
        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)
        tip_map = tooltips or {}

        for label, key in options:
            btn = QPushButton(label, self)
            btn.setProperty("class", "segment-btn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if key in tip_map and tip_map[key]:
                btn.setToolTip(tip_map[key])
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
    Intervalos invertidos (ex: '5-3') são normalizados para a ordem crescente (3-5); tokens vazios
    entre delimitadores (ex: '1,,3') são rejeitados retornando [].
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
                return []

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
    def get_options(self) -> dict[str, Any]:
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
        detected_models: Optional[list[str]] = None,
    ) -> None:
        """Popula combo editável de modelos externos preservando seleção atual."""
        combo_model.blockSignals(True)
        combo_model.clear()
        seen: list[str] = []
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
    ) -> tuple[QComboBox, QLineEdit, QPushButton]:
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

            res_tuple = run_in_background_responsive(
                _fetch_combo_models,
                parent=self,
                disable_widgets=[combo_model, combo_provider],
            )
            if not res_tuple:
                return
            prov, best, detected = res_tuple
            if best and detected:
                self._populate_model_combo(combo_model, best, detected)
                skipped_list = [k for k in prov.skipped_models if k.lower() != best.lower()]
                if skipped_list:
                    skipped_names = ", ".join(skipped_list[:4])
                    QMessageBox.information(
                        self,
                        "Melhor Modelo Selecionado",
                        f"Modelo operacional selecionado: {best}\n\n"
                        f"Ignorados por quota/alta demanda: {skipped_names}",
                    )
            elif detected:
                skipped_lower = {k.lower() for k in prov.skipped_models}
                non_skipped = [m for m in detected if m.lower() not in skipped_lower]
                fallback_model = (
                    (non_skipped[0] if non_skipped else None)
                    or prov._select_best_model(detected)
                    or detected[0]
                )
                self._populate_model_combo(combo_model, fallback_model, detected)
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
        except InterruptedError:
            return
        except Exception as ex:
            safe_err = sanitize_error_message(str(ex), api_key)
            QMessageBox.warning(self, "Falha na Detecção", f"Não foi possível detectar modelos na API:\n{safe_err}")

    def _build_api_provider_block(
        self,
        parent_layout: QVBoxLayout,
        object_name: str,
        margins: tuple[int, int, int, int],
        provider_label: str,
        model_label: str,
        privacy_html: str,
    ) -> tuple[QWidget, QComboBox, QComboBox, QLineEdit, QPushButton, QLineEdit, QLabel]:
        """Constrói o container compartilhado de provedor, modelo remoto, chave e aviso."""
        box = QWidget(self)
        box.setObjectName(object_name)
        api_layout = QVBoxLayout(box)
        api_layout.setContentsMargins(*margins)
        api_layout.setSpacing(6)

        prov_row = QHBoxLayout()
        prov_row.addWidget(QLabel(provider_label))
        combo_provider = QComboBox()
        combo_provider.addItem("Google Gemini (Recomendado)", "gemini")
        combo_provider.addItem("OpenAI (GPT-4o)", "openai")
        combo_provider.addItem("Anthropic (Claude 3.5)", "anthropic")
        combo_provider.addItem("Ollama Local (vLLM)", "ollama")
        combo_provider.addItem("Personalizado", "custom")

        saved_prov = getattr(settings, "api_provider_type", "gemini")
        for i in range(combo_provider.count()):
            if combo_provider.itemData(i) == saved_prov:
                combo_provider.setCurrentIndex(i)
                break
        prov_row.addWidget(combo_provider)
        api_layout.addLayout(prov_row)

        combo_model, txt_model, btn_detect = self._build_api_model_selector(
            api_layout, model_label, saved_prov
        )

        key_row = QHBoxLayout()
        key_row.addWidget(QLabel("<b>Chave de API:</b>"))
        txt_key = QLineEdit()
        txt_key.setEchoMode(QLineEdit.EchoMode.Password)
        txt_key.setPlaceholderText("Cole sua chave aqui (salva de forma criptografada)")
        txt_key.setClearButtonEnabled(True)
        txt_key.setText(get_api_key(f"api_key_{saved_prov}") or "")
        key_row.addWidget(txt_key)
        api_layout.addLayout(key_row)

        lbl_privacy = QLabel(privacy_html)
        lbl_privacy.setObjectName("ApiPrivacyWarning")
        lbl_privacy.setWordWrap(True)
        api_layout.addWidget(lbl_privacy)

        parent_layout.addWidget(box)
        return box, combo_provider, combo_model, txt_model, btn_detect, txt_key, lbl_privacy

    def _handle_api_provider_changed(
        self,
        combo_provider: QComboBox,
        combo_model: QComboBox,
        txt_key: Optional[QLineEdit] = None,
    ) -> None:
        """Atualiza sugestão de modelo e chave ao trocar o provedor de API."""
        prov = combo_provider.currentData()
        if prov in DEFAULT_MODELS:
            self._populate_model_combo(combo_model, DEFAULT_MODELS[prov], [])
        if txt_key is not None:
            txt_key.setText(get_api_key(f"api_key_{prov}") or "")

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

    @staticmethod
    def _classify_vlm_family(model_id: str) -> str:
        low = str(model_id or "").strip().lower()
        if "nuextract" in low:
            return "nuextract"
        if "qwen" in low:
            return "qwen"
        return "other"

    def _init_vlm_model_and_status(
        self,
        layout: QVBoxLayout,
        include_fallback_note: bool = True,
        default_thinking: bool = False,
        tool_context: str = "ocr",
    ) -> None:
        """
        Inicializa o seletor de modelo GGUF descoberto em models/, dica contextual
        de recomendação por ferramenta e o checkbox de Thinking Mode.
        """
        self._vlm_include_fallback_note = include_fallback_note
        self._default_thinking = bool(default_thinking)
        self._vlm_tool_context = tool_context

        layout.addWidget(QLabel("<b>Modelo de IA Local:</b>"))
        self.combo_model = QComboBox()
        self.combo_model.setMinimumContentsLength(12)
        self.combo_model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_model.setToolTip(
            "Recomendação de uso:\n"
            "• Qwen3.5-4B: recomendado para OCR Inteligente (mais rápido e direto em blocos e carimbos).\n"
            "• NuExtract3: recomendado para Transcrição com IA e Modo de Raciocínio (Thinking Mode).\n"
            "Qualquer modelo pode ser utilizado em ambas as ferramentas."
        )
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
            "Habilita raciocínio passo a passo antes da resposta (thinking_mode=True, temperature=0.6).\n"
            "• Funciona melhor no modelo NuExtract3, especialmente em manuscritos e documentos complexos na Transcrição com IA.\n"
            "• Em modelos Qwen3.5 ou em documentos apenas digitados, recomenda-se manter desmarcado para maior velocidade e evitar cortes em páginas longas."
        )
        initial_model_ref = str(self.combo_model.currentData() or self.combo_model.currentText() or "")
        initial_thinking = self._default_thinking
        if self._vlm_tool_context == "local-ai" and self._classify_vlm_family(initial_model_ref) == "qwen":
            initial_thinking = False
        self.chk_thinking.setChecked(initial_thinking)
        layout.addWidget(self.chk_thinking)

        self.lbl_model_hint = QLabel("", self)
        self.lbl_model_hint.setObjectName("VlmModelHintLabel")
        self.lbl_model_hint.setProperty("class", "ModelRecommendationHint")
        self.lbl_model_hint.setProperty("hintTone", "info")
        self.lbl_model_hint.setWordWrap(True)
        layout.addWidget(self.lbl_model_hint)

        self._update_vlm_model_hint()
        self.combo_model.currentIndexChanged.connect(self._on_vlm_model_changed)
        self.chk_thinking.toggled.connect(lambda _checked: self._update_vlm_model_hint())

    def _update_vlm_model_hint(self) -> None:
        """Atualiza a orientação discreta abaixo do seletor conforme modelo, ferramenta e Thinking Mode."""
        if not hasattr(self, "lbl_model_hint"):
            return
        model_ref = str(self.combo_model.currentData() or self.combo_model.currentText() or "")
        has_model = bool(self.combo_model.currentData())
        family = self._classify_vlm_family(model_ref) if has_model else "none"
        thinking_on = bool(hasattr(self, "chk_thinking") and self.chk_thinking.isChecked())
        ctx = getattr(self, "_vlm_tool_context", "ocr")

        tone = "info"
        if not has_model:
            text = (
                "Nenhum modelo VLM encontrado em models/. "
                "Recomendados: Qwen3.5-4B (OCR) e NuExtract3 (Transcrição com IA)."
            )
        elif ctx == "local-ai":
            if family == "nuextract":
                tone = "ok"
                text = (
                    "Recomendado para Transcrição com IA — o NuExtract3 oferece o melhor "
                    "desempenho com Modo de Raciocínio (Thinking Mode), especialmente em manuscritos."
                )
            elif family == "qwen":
                if thinking_on:
                    tone = "warn"
                    text = (
                        "Aviso: no Qwen3.5, o Modo de Raciocínio pode consumir muitos tokens e cortar "
                        "páginas longas. Recomenda-se desmarcá-lo neste modelo ou usar o NuExtract3."
                    )
                else:
                    tone = "info"
                    text = (
                        "Qwen3.5 selecionado (Modo de Raciocínio desmarcado automaticamente). "
                        "Funciona bem em textos diretos; para manuscritos e Thinking Mode, prefira o NuExtract3."
                    )
            else:
                text = (
                    "Dica: NuExtract3 é recomendado para Transcrição com IA (e Thinking Mode); "
                    "Qwen3.5-4B é recomendado para OCR. Qualquer modelo pode ser usado em ambas."
                )
        else:  # ocr
            if family == "qwen":
                if thinking_on:
                    tone = "warn"
                    text = (
                        "Aviso: no Qwen3.5, recomenda-se manter o Modo de Raciocínio desmarcado para "
                        "OCR mais ágil e completo. Para Thinking Mode, prefira o NuExtract3."
                    )
                else:
                    tone = "ok"
                    text = (
                        "Recomendado para OCR Inteligente: o Qwen3.5 é ágil e preciso na leitura "
                        "de blocos, carimbos e trechos degradados."
                    )
            elif family == "nuextract":
                tone = "info"
                text = (
                    "Compatível com OCR. Dica: o Qwen3.5-4B é recomendado para OCR, enquanto o "
                    "NuExtract3 se destaca na Transcrição com IA e no Thinking Mode."
                )
            else:
                text = (
                    "Dica: Qwen3.5-4B é recomendado para OCR e NuExtract3 para Transcrição com IA "
                    "(Thinking Mode). Qualquer modelo pode ser usado em ambas."
                )

        self.lbl_model_hint.setText(text)
        self.lbl_model_hint.setProperty("hintTone", tone)
        self.lbl_model_hint.style().unpolish(self.lbl_model_hint)
        self.lbl_model_hint.style().polish(self.lbl_model_hint)

    def _on_vlm_model_changed(self, index: int) -> None:
        model_rel = self.combo_model.currentData() or ""
        if model_rel:
            settings.selected_model_path = str(model_rel)
            settings.vlm_model_variant = get_model_display_name(model_rel)
            settings.save()
        if getattr(self, "_vlm_tool_context", "ocr") == "local-ai" and hasattr(self, "chk_thinking"):
            family = self._classify_vlm_family(str(model_rel or self.combo_model.currentText() or ""))
            if family == "qwen":
                self.chk_thinking.blockSignals(True)
                self.chk_thinking.setChecked(False)
                self.chk_thinking.blockSignals(False)
            elif family == "nuextract":
                self.chk_thinking.blockSignals(True)
                self.chk_thinking.setChecked(bool(getattr(settings, "thinking_mode_default", True)))
                self.chk_thinking.blockSignals(False)
        self._update_vlm_model_hint()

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
        self._update_vlm_model_hint()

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
        self.btn_browse_output.setIcon(IconProvider.get_icon("folder-open", color=get_token("@text-secondary@"), size=16))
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
        self._init_vlm_model_and_status(
            local_layout,
            include_fallback_note=True,
            default_thinking=False,
            tool_context="ocr",
        )
        layout.addWidget(self.ocr_local_box)

        # Container API Externa: Provedor + Modelo
        (
            self.ocr_api_box,
            self.combo_ocr_provider,
            self.combo_ocr_model,
            self.txt_ocr_model,
            self.btn_ocr_detect_model,
            self.txt_ocr_api_key,
            self.lbl_ocr_api_privacy,
        ) = self._build_api_provider_block(
            layout,
            object_name="OcrApiBox",
            margins=(0, 2, 0, 2),
            provider_label="<b>Provedor do OCR:</b>",
            model_label="<b>Modelo de Visão:</b>",
            privacy_html="⚠️ <b>Aviso:</b> Blocos degradados e manuscritos serão enviados para a API externa configurada via internet.",
        )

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
            parent=self,
            tooltips={
                "hybrid": (
                    "Híbrido (Tesseract + IA Visual / VLM) — Recomendado.\n"
                    "Lê rapidamente textos impressos com o Tesseract 5 e aciona o modelo de IA "
                    "apenas em trechos difíceis, manuscritos, carimbos ou áreas degradadas."
                ),
                "fast": (
                    "Rápido (Somente Tesseract 5 — sem IA).\n"
                    "Máxima velocidade e baixo uso de memória RAM. Ideal para documentos digitados "
                    "ou digitalizações nítidas, sem trechos manuscritos."
                ),
                "accurate": (
                    "Precisão (IA Visual / VLM prioritária).\n"
                    "Direciona mais regiões da página para leitura pela IA visual. "
                    "Oferece maior fidelidade em scans degradados ou manuscritos, porém é mais lento."
                ),
            },
        )
        layout.addWidget(self.seg_mode)
        self.seg_mode.selection_changed.connect(self._on_mode_changed)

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

        # Opções avançadas recolhíveis (expõe opções preservando compatibilidade com testes)
        self.btn_ocr_advanced = QPushButton("▸ Opções Avançadas (OCR / PDF/A)")
        self.btn_ocr_advanced.setCheckable(True)
        self.btn_ocr_advanced.setChecked(False)
        self.btn_ocr_advanced.setProperty("class", "BtnLinkMuted")
        self.btn_ocr_advanced.setCursor(Qt.PointingHandCursor)
        layout.addWidget(self.btn_ocr_advanced)

        self.ocr_advanced_box = QWidget(self)
        adv_layout = QVBoxLayout(self.ocr_advanced_box)
        adv_layout.setContentsMargins(6, 2, 0, 4)
        adv_layout.setSpacing(6)

        self.chk_force_ocr = QCheckBox("Refazer OCR (substituir camada invisível)")
        adv_layout.addWidget(self.chk_force_ocr)

        self.chk_blank = QCheckBox("Ignorar / remover páginas em branco detectadas")
        self.chk_blank.setChecked(bool(getattr(settings, "remove_blank_pages_default", False)))
        adv_layout.addWidget(self.chk_blank)

        self.chk_export_md = QCheckBox("Gerar também transcrição em Markdown (.md)")
        self.chk_export_md.setChecked(False)
        adv_layout.addWidget(self.chk_export_md)

        self.combo_accel = QComboBox()
        self.combo_accel.addItem("Automático (GPU se disponível, senão CPU)", "auto")
        self.combo_accel.addItem("Somente CPU", "cpu")
        self.combo_accel.addItem("GPU (Vulkan / CUDA)", "gpu")
        saved_accel = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
        accel_idx = self.combo_accel.findData(saved_accel)
        if accel_idx >= 0:
            self.combo_accel.setCurrentIndex(accel_idx)
        adv_layout.addWidget(self.combo_accel)

        self.ocr_advanced_box.setVisible(False)
        self.btn_ocr_advanced.toggled.connect(self._on_ocr_advanced_toggled)
        layout.addWidget(self.ocr_advanced_box)

        # 5. Seletor de Destino
        self._init_output_selector(layout, ".pdf", "Arquivo PDF (*.pdf)", "_pesquisavel")

    def _on_ocr_advanced_toggled(self, checked: bool) -> None:
        self.ocr_advanced_box.setVisible(bool(checked))
        self.btn_ocr_advanced.setText(
            "▾ Opções Avançadas (OCR / PDF/A)" if checked else "▸ Opções Avançadas (OCR / PDF/A)"
        )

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

    def _on_ocr_provider_changed(self, index: int) -> None:
        self._handle_api_provider_changed(
            self.combo_ocr_provider,
            self.combo_ocr_model,
            getattr(self, "txt_ocr_api_key", None),
        )

    def _on_mode_changed(self, mode_or_index: Any = "hybrid") -> None:
        """Desabilita opções de IA e aceleração quando o motor Rápido (Tesseract) for selecionado."""
        is_fast = mode_or_index == "fast" or mode_or_index == 1
        self.chk_handwriting.setEnabled(not is_fast)
        self.combo_accel.setEnabled(not is_fast)
        if hasattr(self, "combo_model"):
            has_valid_model = self.combo_model.count() > 0 and bool(self.combo_model.itemData(0))
            self.combo_model.setEnabled((not is_fast) and has_valid_model)
        if hasattr(self, "chk_thinking"):
            self.chk_thinking.setEnabled(not is_fast)

    def get_options(self) -> dict[str, Any]:
        mode_val = self.seg_mode.get_active() or "hybrid"
        lang_val = self.combo_lang.currentData() or ("eng" if self.combo_lang.currentIndex() == 1 else "por")
        if hasattr(self, "combo_accel"):
            accel_val = self.combo_accel.currentData() or ("cpu" if self.combo_accel.currentIndex() == 1 else ("gpu" if self.combo_accel.currentIndex() == 2 else "auto"))
        else:
            accel_val = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
        force_ocr_bool = self.chk_force_ocr.isChecked()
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
        self.seg_mode.set_active("hybrid")
        self.combo_lang.setCurrentIndex(0)
        saved_accel = (getattr(settings, "vlm_acceleration", "auto") or "auto").strip().lower()
        accel_idx = self.combo_accel.findData(saved_accel)
        self.combo_accel.setCurrentIndex(accel_idx if accel_idx >= 0 else 0)
        self.chk_handwriting.setChecked(True)
        self.chk_force_ocr.setChecked(False)
        self.chk_deskew.setChecked(bool(getattr(settings, "auto_deskew_default", True)))
        self.chk_blank.setChecked(bool(getattr(settings, "remove_blank_pages_default", False)))
        self.chk_pdfa.setChecked(True)
        self.chk_export_md.setChecked(False)
        if hasattr(self, "txt_ocr_api_key"):
            self.txt_ocr_api_key.clear()
        self.output_path_edit.clear()
        self._on_mode_changed("hybrid")


# 2. AuditNER
class NEROptionsWidget(BaseToolOptionsWidget):
    """Opções de extração, revisão interativa, tarjamento manual e exportação do AuditNER."""

    manual_mode_toggled = Signal(bool)
    undo_requested = Signal()
    entity_focus_requested = Signal(str)
    entity_remove_requested = Signal(str)
    export_redacted_pdf_requested = Signal(str)
    export_excel_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        layout.addWidget(QLabel("<b>Entidades a Mapear (Etapa 1):</b>"))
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

        self.chk_strict_mod11 = QCheckBox("Validar CPFs e CNPJs na regra da Receita (ignorar simulados/erros de OCR)")
        self.chk_strict_mod11.setToolTip(
            "Desmarcado (padrão recomendado para LGPD): inclui também CPFs/CNPJs simulados ou com erro de leitura "
            "do OCR, evitando que dados sensíveis fiquem sem tarja.\n\n"
            "Marcado: aplica a validação matemática oficial dos dígitos verificadores da Receita Federal (Módulo 11) "
            "e ignora sequências inválidas ou fictícias."
        )
        self.chk_strict_mod11.setChecked(False)
        layout.addWidget(self.chk_strict_mod11)

        # Revisão Interativa e Tarjamento Manual
        layout.addWidget(QLabel("<b>Revisão e Tarjamento Manual:</b>"))
        review_btn_row = QHBoxLayout()
        review_btn_row.setContentsMargins(0, 0, 0, 0)
        review_btn_row.setSpacing(6)

        self.btn_manual_redact = QPushButton("Desenhar Tarja Manual")
        self.btn_manual_redact.setObjectName("BtnManualRedact")
        self.btn_manual_redact.setCheckable(True)
        self.btn_manual_redact.setCursor(Qt.PointingHandCursor)
        self.btn_manual_redact.setToolTip(
            "Ativa o desenho livre de retângulos de tarjamento diretamente sobre a folha (inclusive em imagens/escaneados)."
        )
        self.btn_manual_redact.toggled.connect(self.manual_mode_toggled.emit)
        review_btn_row.addWidget(self.btn_manual_redact, stretch=1)

        self.btn_undo_redact = QPushButton("Desfazer")
        self.btn_undo_redact.setObjectName("BtnUndoRedact")
        self.btn_undo_redact.setCursor(Qt.PointingHandCursor)
        self.btn_undo_redact.setToolTip("Desfazer última alteração na revisão (Ctrl+Z)")
        self.btn_undo_redact.setEnabled(False)
        self.btn_undo_redact.clicked.connect(self.undo_requested.emit)
        review_btn_row.addWidget(self.btn_undo_redact)
        layout.addLayout(review_btn_row)

        self.lbl_review_summary = QLabel("Nenhuma marcação nesta folha • 0 no documento")
        self.lbl_review_summary.setProperty("class", "ToolCardDesc")
        self.lbl_review_summary.setWordWrap(True)
        layout.addWidget(self.lbl_review_summary)

        self.list_page_entities = QListWidget(self)
        self.list_page_entities.setObjectName("NerEntitiesList")
        self.list_page_entities.setMaximumHeight(165)
        self.list_page_entities.setMinimumHeight(64)
        self.list_page_entities.itemClicked.connect(self._on_entity_item_clicked)
        layout.addWidget(self.list_page_entities)

        # Etapa 2: Exportação pós-revisão
        layout.addWidget(QLabel("<b>Exportar Após Revisão (Etapa 2):</b>"))
        self._init_output_selector(
            layout,
            ".pdf",
            "Arquivo PDF (*.pdf)",
            "_tarjado_lgpd",
            label_text="<b>Local de Salvamento (Saída):</b>",
        )

        export_row = QVBoxLayout()
        export_row.setContentsMargins(0, 2, 0, 0)
        export_row.setSpacing(6)

        self.btn_generate_redacted_pdf = QPushButton("Gerar PDF Tarjado (LGPD)")
        self.btn_generate_redacted_pdf.setObjectName("BtnGenerateRedactedPdf")
        self.btn_generate_redacted_pdf.setProperty("class", "btn-apply-config")
        self.btn_generate_redacted_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_generate_redacted_pdf.setMinimumHeight(34)
        self.btn_generate_redacted_pdf.setEnabled(False)
        self.btn_generate_redacted_pdf.clicked.connect(
            lambda: self.export_redacted_pdf_requested.emit(self.output_path_edit.text().strip())
        )
        export_row.addWidget(self.btn_generate_redacted_pdf)

        self.btn_export_excel = QPushButton("Exportar Relatório Excel (.xlsx)")
        self.btn_export_excel.setObjectName("BtnExportNerExcel")
        self.btn_export_excel.setProperty("class", "BtnDropzoneSecondary")
        self.btn_export_excel.setCursor(Qt.PointingHandCursor)
        self.btn_export_excel.setMinimumHeight(32)
        self.btn_export_excel.setEnabled(False)
        self.btn_export_excel.clicked.connect(
            lambda: self.export_excel_requested.emit(self.output_path_edit.text().strip())
        )
        export_row.addWidget(self.btn_export_excel)

        layout.addLayout(export_row)

    def _on_entity_item_clicked(self, item: QListWidgetItem) -> None:
        entity_id = item.data(Qt.UserRole)
        if entity_id:
            self.entity_focus_requested.emit(str(entity_id))

    def set_manual_mode_checked(self, enabled: bool) -> None:
        self.btn_manual_redact.blockSignals(True)
        self.btn_manual_redact.setChecked(bool(enabled))
        self.btn_manual_redact.blockSignals(False)

    def update_review_state(
        self,
        page_entities: list[Any],
        total_doc_count: int,
        can_undo: bool = False,
        selected_id: Optional[str] = None,
    ) -> None:
        """Atualiza resumo, lista rápida dos blocos da página atual e botões de exportação."""
        page_count_ents = len(page_entities)
        if page_count_ents == 0:
            page_txt = "Nenhuma marcação nesta folha"
        elif page_count_ents == 1:
            page_txt = "1 marcação nesta folha"
        else:
            page_txt = f"{page_count_ents} marcações nesta folha"
        self.lbl_review_summary.setText(f"{page_txt} • {total_doc_count} no documento")
        self.btn_undo_redact.setEnabled(bool(can_undo))
        has_any = total_doc_count > 0
        self.btn_generate_redacted_pdf.setEnabled(has_any)
        self.btn_export_excel.setEnabled(has_any)

        self.list_page_entities.blockSignals(True)
        self.list_page_entities.clear()
        for ent in page_entities:
            eid = str(getattr(ent, "entity_id", "") or "")
            etype = str(getattr(ent, "entity_type", "") or "").strip().upper()
            is_manual = bool(getattr(ent, "is_manual", False)) or etype == "TARJA_MANUAL"
            raw_or_norm = str(getattr(ent, "normalized_value", "") or getattr(ent, "raw_value", "") or "")
            if is_manual:
                display_val = "Tarja Manual"
                type_badge = "MANUAL"
            elif etype in PII_ENTITY_TYPES:
                display_val = mask_pii_value(etype, raw_or_norm)
                type_badge = etype
            else:
                display_val = raw_or_norm
                type_badge = etype
            if len(display_val) > 26:
                display_val = display_val[:23] + "..."

            item = QListWidgetItem(self.list_page_entities)
            item.setData(Qt.UserRole, eid)
            item.setSizeHint(QSize(0, 28))

            row_w = QWidget(self.list_page_entities)
            row_l = QHBoxLayout(row_w)
            row_l.setContentsMargins(6, 2, 4, 2)
            row_l.setSpacing(6)

            lbl = QLabel(f"[{type_badge}] {display_val}", row_w)
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setProperty("class", "NerEntityRowLabel")
            row_l.addWidget(lbl, stretch=1)

            btn_del = QPushButton("×", row_w)
            btn_del.setProperty("class", "BtnEntityRowRemove")
            btn_del.setFixedSize(20, 20)
            btn_del.setCursor(Qt.PointingHandCursor)
            btn_del.setToolTip("Remover este bloco")
            btn_del.clicked.connect(lambda _chk=False, target_id=eid: self.entity_remove_requested.emit(target_id))
            row_l.addWidget(btn_del)

            self.list_page_entities.addItem(item)
            self.list_page_entities.setItemWidget(item, row_w)
            if selected_id and eid == selected_id:
                self.list_page_entities.setCurrentItem(item)
        self.list_page_entities.blockSignals(False)

    def get_options(self) -> dict[str, Any]:
        return {
            "scan_cpf": self.chk_cpf.isChecked(),
            "scan_cnpj": self.chk_cnpj.isChecked(),
            "scan_valor": self.chk_valor.isChecked(),
            "scan_data": self.chk_data.isChecked(),
            "scan_processo": self.chk_processo.isChecked(),
            "scan_lgpd_extra": self.chk_lgpd_extra.isChecked(),
            "strict_mod11": self.chk_strict_mod11.isChecked(),
            "export_xlsx": False,
            "redact_pdf": False,
            "output_path": self.output_path_edit.text().strip(),
        }

    def reset_options(self) -> None:
        self.chk_cpf.setChecked(True)
        self.chk_cnpj.setChecked(True)
        self.chk_valor.setChecked(True)
        self.chk_data.setChecked(True)
        self.chk_processo.setChecked(False)
        self.chk_lgpd_extra.setChecked(False)
        self.chk_strict_mod11.setChecked(False)
        self.set_manual_mode_checked(False)
        self.output_path_edit.clear()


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
        self._init_vlm_model_and_status(
            local_layout,
            include_fallback_note=False,
            default_thinking=bool(getattr(settings, "thinking_mode_default", True)),
            tool_context="local-ai",
        )
        layout.addWidget(self.local_box)

        # Container 2: API Externa (Provedores Gemini, GPT, Claude)
        (
            self.api_box,
            self.combo_tool_provider,
            self.combo_tool_model,
            self.txt_tool_model,
            self.btn_tool_detect_model,
            self.txt_tool_api_key,
            self.lbl_api_privacy,
        ) = self._build_api_provider_block(
            layout,
            object_name="AiApiBox",
            margins=(0, 4, 0, 4),
            provider_label="<b>Provedor de Nuvem:</b>",
            model_label="<b>Modelo Remoto:</b>",
            privacy_html=(
                "⚠️ <b>Aviso de Soberania:</b> As páginas selecionadas serão enviadas via internet "
                "para o provedor externo configurado. Requer consentimento na execução."
            ),
        )

        # Alternância entre Local e API
        self.rb_engine_local.toggled.connect(self._on_engine_toggled)
        self.combo_tool_provider.currentIndexChanged.connect(self._on_tool_provider_changed)
        self.btn_tool_detect_model.clicked.connect(
            lambda: self._detect_models_for_combo(self.combo_tool_provider, self.combo_tool_model, self.txt_tool_api_key)
        )
        self._on_engine_toggled()

        # 2. Seleção de Páginas
        self._init_page_selector(layout, "<b>Páginas para Transcrever:</b>", include_export_only_toggle=False)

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
        rules = get_all_prompt_rules(builtin_only=True)
        for r in rules:
            chk = QCheckBox(r["title"])
            chk.setToolTip(r.get("description", ""))
            is_act = bool(r["is_active"])
            chk.setChecked(is_act)
            rule_id = r.get("id")
            if rule_id is not None:
                chk.toggled.connect(
                    lambda checked, rid=int(rule_id): toggle_prompt_rule(rid, bool(checked))
                )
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

    def _on_tool_provider_changed(self, index: int) -> None:
        self._handle_api_provider_changed(
            self.combo_tool_provider,
            self.combo_tool_model,
            getattr(self, "txt_tool_api_key", None),
        )

    def get_options(self) -> dict[str, Any]:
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
        self._update_vlm_model_hint()
        self.combo_page_scope.setCurrentIndex(0)
        self.pages_input.clear()
        if hasattr(self, "combo_lang"):
            saved_lang = getattr(settings, "ocr_language", "por") or "por"
            self.combo_lang.setCurrentIndex(1 if saved_lang == "eng" else 0)
        if hasattr(self, "txt_tool_api_key"):
            self.txt_tool_api_key.clear()
        for code, chk in self.rule_checkboxes.items():
            chk.setChecked(self.rule_defaults.get(code, True))
        self.prompt_edit.clear()
        self.output_path_edit.clear()


def create_tool_options_widget(tool_id: str) -> BaseToolOptionsWidget:
    """Fábrica de formulários para as 3 ferramentas oficiais."""
    factories = {
        "ocr": OCROptionsWidget,
        "auditner": NEROptionsWidget,
        "local-ai": AIOptionsWidget,
    }
    widget_cls = factories.get(tool_id, BaseToolOptionsWidget)
    return widget_cls()
