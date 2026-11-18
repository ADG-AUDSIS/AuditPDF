"""
Diálogo Modal de Consentimento Explícito para IA Externa em Nuvem.
Garante que o usuário seja formalmente advertido sobre a saída de dados da máquina local.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import logging
from typing import Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QCheckBox
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from src.ui.components.icon_provider import IconProvider

logger = logging.getLogger("AuditPDF.AIConsent")

# Flag em memória para rastrear consentimento na sessão ativa
_SESSION_CONSENT_GRANTED = False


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

        # Corpo com explicações detalhadas
        msg_label = QLabel(
            f"Você solicitou a execução de inteligência artificial através de um provedor externo:<br/>"
            f"• <b>Destino da Conexão:</b> <code>{target_url}</code><br/>"
            f"• <b>Modelo Solicitado:</b> <code>{model_name}</code><br/><br/>"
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


def ensure_external_ai_consent(target_url: str, model_name: str, parent=None) -> bool:
    """
    Exibe o diálogo de consentimento antes da primeira chamada externa na sessão.
    Retorna True se autorizado, False se cancelado/rejeitado.
    """
    global _SESSION_CONSENT_GRANTED
    if _SESSION_CONSENT_GRANTED:
        return True

    dlg = ExternalAIConsentDialog(target_url=target_url, model_name=model_name, parent=parent)
    if dlg.exec() == QDialog.Accepted:
        _SESSION_CONSENT_GRANTED = True
        logger.info(f"Consentimento de IA externa concedido para a sessão atual ({target_url}).")
        return True

    logger.info("Usuário rejeitou o consentimento de saída de dados para IA externa.")
    return False


class ExternalAIConsentModal(ExternalAIConsentDialog):
    """Alias e helper estático para conformidade de chamadas modais."""
    @classmethod
    def request_consent_if_needed(cls, parent=None) -> bool:
        from src.config.settings import settings
        return ensure_external_ai_consent(
            target_url=getattr(settings, "api_base_url", "https://generativelanguage.googleapis.com"),
            model_name=getattr(settings, "api_model_name", "gemini-2.5-flash"),
            parent=parent,
        )
