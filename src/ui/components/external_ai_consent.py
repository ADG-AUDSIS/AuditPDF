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
Diálogo Modal de Consentimento Explícito para IA Externa em Nuvem.
Garante que o usuário seja formalmente advertido sobre a saída de dados da máquina local.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import html
import logging
import threading
from typing import Optional
from urllib.parse import urlparse

from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from src.ui.components.icon_provider import IconProvider
from src.ui.theme import PALETA

logger = logging.getLogger("AuditPDF.AIConsent")

# Lock e rastreamento em memória dos destinos (url|provedor|modelo) consentidos na sessão ativa
_CONSENT_LOCK = threading.RLock()
_SESSION_CONSENTED_TARGETS: set[str] = set()


def _normalize_target_key(
    target_url: str,
    provider_type: str = "",
    model_name: str = "",
    purpose: str = "document_transmission",
) -> str:
    """Extrai chave normalizada (propósito + esquema + host/porta + path + provedor + modelo) de um destino externo."""
    raw = (target_url or "").strip()
    if not raw:
        host_part = "unknown"
    else:
        parsed = urlparse(raw)
        host_part = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}" if parsed.netloc else raw.lower()
    prov = (provider_type or "").strip().lower()
    mod = (model_name or "").strip().lower()
    purp = (purpose or "document_transmission").strip().lower()
    return f"{purp}|{host_part}|{prov}|{mod}"


class ExternalAIConsentDialog(QDialog):
    """Diálogo modal com aviso ostensivo sobre transferência de dados para fora da estação."""

    def __init__(self, target_url: str, model_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Aviso de Segurança — Envio de Dados para IA Externa")
        self.setModal(True)
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # Cabeçalho de Alerta
        alert_box = QFrame(self)
        alert_box.setObjectName("ConsentAlertBox")
        alert_layout = QHBoxLayout(alert_box)

        icon_lbl = QLabel(alert_box)
        icon_lbl.setPixmap(IconProvider.get_icon("shield-alert", color=PALETA["laranja"], size=28).pixmap(28, 28))
        alert_layout.addWidget(icon_lbl)

        header_text = QVBoxLayout()
        title = QLabel("<b>Atenção: A aplicação deixará de operar em modo 100% Offline</b>", alert_box)
        title.setObjectName("ConsentAlertTitle")
        header_text.addWidget(title)
        alert_layout.addLayout(header_text)
        layout.addWidget(alert_box)

        # Corpo com explicações detalhadas (campos dinâmicos escapados contra HTML injection)
        safe_url = html.escape(str(target_url))
        safe_model = html.escape(str(model_name))
        msg_label = QLabel(
            f"Você solicitou a execução de inteligência artificial através de um provedor externo:<br/>"
            f"• <b>Destino da Conexão:</b> <code>{safe_url}</code><br/>"
            f"• <b>Modelo Solicitado:</b> <code>{safe_model}</code><br/><br/>"
            f"<b>Impactos de Privacidade e Segurança (LGPD):</b><br/>"
            f"1. As imagens das folhas selecionadas e o conteúdo textual serão <b>transmitidos via internet</b>.<br/>"
            f"2. Dados de processos administrativos, autos e eventuais informações sensíveis sairão desta estação.<br/>"
            f"3. Certifique-se de que o uso de nuvem externa para este documento possui autorização institucional.<br/>",
            self
        )
        msg_label.setObjectName("ConsentMessageLabel")
        msg_label.setWordWrap(True)
        msg_label.setTextFormat(Qt.RichText)
        layout.addWidget(msg_label)

        # Confirmação
        self.chk_confirm = QCheckBox("Estou ciente de que as informações do documento serão enviadas para fora da máquina local.", self)
        self.chk_confirm.setObjectName("ConsentConfirmCheck")
        layout.addWidget(self.chk_confirm)

        # Botões de Ação
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        self.btn_cancel = QPushButton(" Cancelar e Usar IA Local (Offline)", self)
        self.btn_cancel.setObjectName("BtnConsentCancel")
        self.btn_cancel.setProperty("class", "btn-cancel-config")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_allow = QPushButton(" Autorizar Envio para Nuvem", self)
        self.btn_allow.setObjectName("BtnConsentAllow")
        self.btn_allow.setProperty("class", "btn-apply-config")
        self.btn_allow.setCursor(Qt.PointingHandCursor)
        self.btn_allow.setEnabled(False)
        self.btn_allow.clicked.connect(self.accept)

        self.chk_confirm.toggled.connect(self.btn_allow.setEnabled)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_allow)
        layout.addLayout(btn_layout)


def clear_session_consent() -> None:
    """Revoga todas as autorizações de IA externa concedidas na sessão ativa."""
    with _CONSENT_LOCK:
        _SESSION_CONSENTED_TARGETS.clear()
    logger.info("Consentimentos de sessão para IA externa revogados.")


def ensure_external_ai_consent(
    target_url: str,
    model_name: str,
    parent=None,
    provider_type: str = "",
    purpose: str = "document_transmission",
) -> bool:
    """
    Exibe o diálogo de consentimento antes da primeira chamada externa para cada destino na sessão.
    Consentimentos de teste de conexão (`purpose='connection_test'`) nunca autorizam envio documental.
    Retorna True se autorizado, False se cancelado/rejeitado ou fora da GUI thread.
    """
    target_key = _normalize_target_key(target_url, provider_type, model_name, purpose=purpose)
    with _CONSENT_LOCK:
        if target_key in _SESSION_CONSENTED_TARGETS:
            return True

    app = QApplication.instance()
    if app is None or QThread.currentThread() is not app.thread():
        logger.error("Diálogo de consentimento externo recusado fora da thread principal da UI.")
        return False

    dlg = ExternalAIConsentDialog(target_url=target_url, model_name=model_name, parent=parent)
    if dlg.exec() == QDialog.Accepted:
        with _CONSENT_LOCK:
            _SESSION_CONSENTED_TARGETS.add(target_key)
        logger.info(f"Consentimento de IA externa ({purpose}) concedido para a sessão atual ({target_url}).")
        return True

    logger.info("Usuário rejeitou o consentimento de saída de dados para IA externa.")
    return False


class ExternalAIConsentModal(ExternalAIConsentDialog):
    """Alias e helper estático para conformidade de chamadas modais."""
    @classmethod
    def request_consent_if_needed(
        cls,
        parent=None,
        target_url: Optional[str] = None,
        model_name: Optional[str] = None,
        provider_type: Optional[str] = None,
        purpose: str = "document_transmission",
    ) -> bool:
        from src.config.settings import settings
        from src.engines.providers.api_provider import DEFAULT_ENDPOINTS, DEFAULT_MODELS

        if bool(getattr(settings, "strict_offline_lock", True)):
            logger.info("Consentimento de IA externa negado: trava estrita offline (strict_offline_lock) está ativa.")
            return False

        app = QApplication.instance()
        if app is None or QThread.currentThread() is not app.thread():
            logger.error("Consentimento de IA externa recusado fora da thread principal da UI.")
            return False

        saved_provider = (getattr(settings, "api_provider_type", "gemini") or "gemini").lower()
        effective_provider = (provider_type or saved_provider).lower()
        saved_base_url = getattr(settings, "api_base_url", "") if effective_provider == saved_provider else ""
        resolved_url = (
            target_url
            or saved_base_url
            or DEFAULT_ENDPOINTS.get(effective_provider, "https://generativelanguage.googleapis.com")
        )
        resolved_model = (
            model_name
            or (getattr(settings, "api_model_name", "") if effective_provider == saved_provider else "")
            or DEFAULT_MODELS.get(effective_provider, "gemini-2.5-flash")
        )
        return ensure_external_ai_consent(
            target_url=resolved_url,
            model_name=resolved_model,
            parent=parent,
            provider_type=effective_provider,
            purpose=purpose,
        )
