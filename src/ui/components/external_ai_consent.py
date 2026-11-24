"""
Diálogo Modal de Consentimento Explícito para IA Externa em Nuvem.
Garante que o usuário seja formalmente advertido sobre a saída de dados da máquina local.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import html
import logging
from typing import Optional, Set
from urllib.parse import urlparse

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QCheckBox
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from src.ui.components.icon_provider import IconProvider

logger = logging.getLogger("AuditPDF.AIConsent")

# Rastreamento em memória dos destinos já consentidos na sessão ativa
_SESSION_CONSENTED_TARGETS: Set[str] = set()
_SESSION_CONSENT_GRANTED = False


def _normalize_target_key(target_url: str) -> str:
    """Extrai a chave normalizada (esquema + host/porta) de um destino externo."""
    raw = (target_url or "").strip()
    if not raw:
        return "unknown"
    parsed = urlparse(raw)
    if parsed.netloc:
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    return raw.lower()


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
        icon_lbl.setPixmap(IconProvider.get_icon("shield-alert", color="#fc814a", size=28).pixmap(28, 28))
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
    global _SESSION_CONSENT_GRANTED
    _SESSION_CONSENTED_TARGETS.clear()
    _SESSION_CONSENT_GRANTED = False
    logger.info("Consentimentos de sessão para IA externa revogados.")


def has_session_consent(target_url: str) -> bool:
    """Indica se o destino externo já recebeu consentimento explícito nesta sessão."""
    return _normalize_target_key(target_url) in _SESSION_CONSENTED_TARGETS


def ensure_external_ai_consent(target_url: str, model_name: str, parent=None) -> bool:
    """
    Exibe o diálogo de consentimento antes da primeira chamada externa para cada destino na sessão.
    Retorna True se autorizado, False se cancelado/rejeitado.
    """
    global _SESSION_CONSENT_GRANTED
    target_key = _normalize_target_key(target_url)
    if target_key in _SESSION_CONSENTED_TARGETS:
        return True

    dlg = ExternalAIConsentDialog(target_url=target_url, model_name=model_name, parent=parent)
    if dlg.exec() == QDialog.Accepted:
        _SESSION_CONSENTED_TARGETS.add(target_key)
        _SESSION_CONSENT_GRANTED = True
        logger.info(f"Consentimento de IA externa concedido para a sessão atual ({target_url}).")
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
    ) -> bool:
        from src.config.settings import settings
        from src.engines.providers.api_provider import DEFAULT_ENDPOINTS, DEFAULT_MODELS

        if bool(getattr(settings, "strict_offline_lock", True)):
            logger.info("Consentimento de IA externa negado: trava estrita offline (strict_offline_lock) está ativa.")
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
        )
