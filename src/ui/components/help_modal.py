"""
Modal de Documentação, Atalhos de Teclado e Suporte Técnico CGM (help_modal).
AuditPDF - CGM-Rio.
"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton,
    QTabWidget, QTextBrowser
)
from PySide6.QtCore import Qt

class HelpModal(QDialog):
    """Diálogo de ajuda, conformidade LGPD e guia prático institucional."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("help-modal")
        self.setWindowTitle("Documentação e Suporte Técnico CGM — AuditPDF")
        self.setMinimumSize(580, 420)
        self.resize(680, 480)

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Cabeçalho
        title = QLabel("Documentação e Suporte Técnico CGM")
        title.setStyleSheet("font-size: 18px; font-weight: 800; color: #293241;")
        layout.addWidget(title)

        sub = QLabel("Sistema Unificado de Análise Documental, OCR e Inteligência Local")
        sub.setStyleSheet("font-size: 12px; color: #64748b;")
        layout.addWidget(sub)

        # Abas de Conteúdo
        self.tabs = QTabWidget()

        # Aba 1: Guia Rápido
        guide_browser = QTextBrowser()
        guide_browser.setHtml("""
            <h3>Como utilizar o AuditPDF:</h3>
            <ol>
                <li><b>Abrir Processo:</b> Arraste um arquivo PDF para a prancha central ou clique em <i>Selecionar Arquivo</i>.</li>
                <li><b>Escolher Ferramenta:</b> No painel direito, selecione uma das 14 ferramentas (ex: <i>OCR & PDF/A</i> ou <i>Extrair Tabelas</i>).</li>
                <li><b>Configurar e Executar:</b> Ajuste os parâmetros na gaveta e clique em <b>[▶ Executar Tarefa]</b>.</li>
                <li><b>Acompanhar Telemetria:</b> O progresso em lotes de 50 páginas garante que sua estação não trave mesmo em processos volumosos.</li>
            </ol>
        """)
        self.tabs.addTab(guide_browser, "Guia Rápido")

        # Aba 2: Atalhos de Teclado
        shortcuts_browser = QTextBrowser()
        shortcuts_browser.setHtml("""
            <h3>Atalhos Rápidos de Produtividade:</h3>
            <table border="1" cellpadding="6" style="border-collapse: collapse; border-color: #e2e8f0; width: 100%;">
                <tr style="background-color: #f1f5f9;"><th>Atalho</th><th>Ação</th></tr>
                <tr><td><b>Ctrl + O</b></td><td>Abrir documento PDF ou autos do SEI-Rio</td></tr>
                <tr><td><b>Ctrl + P</b></td><td>Abrir gaveta de OCR e Geração de PDF/A</td></tr>
                <tr><td><b>Ctrl + E</b></td><td>Abrir gaveta de Extração de Tabelas para Excel</td></tr>
                <tr><td><b>Ctrl + K</b></td><td>Ativar barra de busca global de comandos e texto</td></tr>
                <tr><td><b>R</b></td><td>Girar folha atual em 90° no sentido horário</td></tr>
                <tr><td><b>Delete</b></td><td>Excluir folha atual (com confirmação)</td></tr>
                <tr><td><b>+ / -</b></td><td>Aumentar / Diminuir zoom do visualizador</td></tr>
                <tr><td><b>Esc</b></td><td>Retornar ao catálogo de ferramentas</td></tr>
            </table>
        """)
        self.tabs.addTab(shortcuts_browser, "Atalhos de Teclado")

        # Aba 3: Privacidade e LGPD
        privacy_browser = QTextBrowser()
        privacy_browser.setHtml("""
            <h3>Garantia de Soberania de Dados e LGPD (Lei nº 13.709/2018):</h3>
            <p>O <b>AuditPDF</b> foi desenvolvido com arquitetura <b>100% offline</b>:</p>
            <ul>
                <li><b>Zero Telemetria:</b> Nenhum dado, métrica ou documento sai da sua máquina.</li>
                <li><b>Zero Serviços em Nuvem:</b> Todos os motores (Tesseract, MuPDF e IA Qwen2.5-VL) executam localmente na CPU da estação.</li>
                <li><b>Segurança Probatória:</b> Toda ação é registrada em trilha imutável local com hash SHA-256 no perfil do usuário.</li>
            </ul>
        """)
        self.tabs.addTab(privacy_browser, "Privacidade e LGPD")

        # Aba 4: Suporte Técnico CGM
        support_browser = QTextBrowser()
        support_browser.setHtml("""
            <h3>Suporte Técnico Institucional:</h3>
            <p><b>Assessoria de Dados e Gestão da Informação (ADG)</b><br>
            Auditoria-Geral / Subcontroladoria de Auditoria e Conformidade (SUBAC)<br>
            Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)</p>
            <p>Para dúvidas, reporte de problemas ou sugestões de prompts de auditoria, entre em contato via chamado interno ou canal institucional.</p>
        """)
        self.tabs.addTab(support_browser, "Suporte Técnico CGM")

        layout.addWidget(self.tabs, stretch=1)

        # Botão Fechar
        btn_close = QPushButton("Fechar")
        btn_close.setMinimumHeight(34)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignRight)
