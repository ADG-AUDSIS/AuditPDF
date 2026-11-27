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
Modal de Documentação, Atalhos de Teclado e Suporte Técnico CGM (help_modal).
AuditPDF - CGM-Rio.
"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton,
    QTabWidget, QTextBrowser
)
from PySide6.QtCore import Qt

from src.config.constants import APP_NAME, APP_VERSION
from src.config.settings import settings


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
        title.setObjectName("HelpModalTitle")
        layout.addWidget(title)

        sub = QLabel("Sistema de OCR Inteligente Híbrido (Tesseract + VLM Local) e Análise Documental Local")
        sub.setObjectName("HelpModalSubtitle")
        layout.addWidget(sub)

        # Abas de Conteúdo
        self.tabs = QTabWidget()

        # Aba 1: Guia Rápido
        guide_browser = QTextBrowser()
        guide_browser.setOpenExternalLinks(False)
        guide_browser.setOpenLinks(False)
        guide_browser.setHtml("""
            <h3>Como utilizar o AuditPDF:</h3>
            <ol>
                <li><b>Abrir Processo:</b> Arraste um arquivo PDF, Markdown (.md) ou imagem (PNG, JPG, TIFF, BMP, WEBP) para a prancha central ou clique em <i>Selecionar Arquivo</i> (Ctrl+O).</li>
                <li><b>Escolher Ferramenta:</b> Selecione uma das ferramentas oficiais especializadas:
                    <ul>
                        <li><b>OCR Inteligente:</b> Reconhecimento óptico híbrido (Tesseract + modelo VLM local em <code>models/</code>) e geração de PDF/A pesquisável.</li>
                        <li><b>Transcrição com IA:</b> Transcrição de alta fidelidade para manuscritos e carimbos ilegíveis com o modelo VLM configurado (recomendações testadas: NuExtract3 ou Qwen3-VL).</li>
                        <li><b>AuditNER &amp; LGPD:</b> Identificação e tarjamento de dados pessoais e sensíveis (CPF, CNPJ, Processo SEI, valores BRL, datas, e-mails, telefones e nomes LGPD) com validação Módulo 11.</li>
                    </ul>
                </li>
                <li><b>Configurar e Executar:</b> Ajuste o intervalo de folhas, o modelo de IA (.gguf) e parâmetros na gaveta e clique em <b>[Executar Tarefa]</b>.</li>
                <li><b>Acompanhar Telemetria:</b> O progresso em lotes com checkpoint seguro opera com teto de 2.048 MB de RAM para buffers do pipeline.</li>
            </ol>
        """)
        self.tabs.addTab(guide_browser, "Guia Rápido")

        # Aba 2: Atalhos de Teclado
        is_dark = str(getattr(settings, "theme", "light") or "light").strip().lower() == "dark"
        tbl_border = "#2c3340" if is_dark else "#e2e8f0"
        tbl_hdr_bg = "#242936" if is_dark else "#f1f5f9"
        tbl_hdr_fg = "#f1f5f9" if is_dark else "#293241"
        shortcuts_browser = QTextBrowser()
        shortcuts_browser.setOpenExternalLinks(False)
        shortcuts_browser.setOpenLinks(False)
        shortcuts_browser.setHtml(f"""
            <h3>Atalhos Rápidos de Produtividade:</h3>
            <table border="1" cellpadding="6" style="border-collapse: collapse; border-color: {tbl_border}; width: 100%;">
                <tr style="background-color: {tbl_hdr_bg}; color: {tbl_hdr_fg};"><th>Atalho</th><th>Ação</th></tr>
                <tr><td><b>Ctrl + O</b></td><td>Abrir documento PDF, imagem ou Markdown</td></tr>
                <tr><td><b>Ctrl + P</b></td><td>Abrir gaveta de OCR Inteligente (quando houver PDF ativo)</td></tr>
                <tr><td><b>Ctrl + I</b></td><td>Abrir gaveta de Transcrição com IA (quando houver PDF ativo)</td></tr>
                <tr><td><b>Ctrl + K / Ctrl + F</b></td><td>Ativar barra de busca global no catálogo ou texto do documento</td></tr>
                <tr><td><b>F3 / Shift + F3</b></td><td>Avançar ou retornar entre ocorrências da busca no documento</td></tr>
                <tr><td><b>Ctrl + + / Ctrl + - / Ctrl + 0</b></td><td>Aumentar / Diminuir / Redefinir zoom do visualizador</td></tr>
                <tr><td><b>Esc</b></td><td>Retornar ao catálogo de ferramentas / Fechar gaveta ativa</td></tr>
            </table>
        """)
        self.tabs.addTab(shortcuts_browser, "Atalhos de Teclado")

        # Aba 3: Privacidade e LGPD
        privacy_browser = QTextBrowser()
        privacy_browser.setOpenExternalLinks(False)
        privacy_browser.setOpenLinks(False)
        privacy_browser.setHtml("""
            <h3>Garantia de Soberania de Dados e LGPD (Lei nº 13.709/2018):</h3>
            <p>O <b>AuditPDF</b> foi concebido sob o princípio de soberania de dados e privacidade por design:</p>
            <ul>
                <li><b>Operação Offline por Padrão:</b> Nenhuma telemetria ou envio em nuvem ocorre sem solicitação explícita, desbloqueio de trava offline e consentimento por sessão.</li>
                <li><b>Execução Local sem Nuvem:</b> O motor Tesseract OCR e os modelos VLM locais (.gguf em <code>models/</code>, ex.: recomendações testadas NuExtract3 ou Qwen3-VL) operam estritamente no hardware local.</li>
                <li><b>Conformidade Regulatória LGPD:</b> Detecção nativa de dados pessoais e sensíveis (CPF/CNPJ Módulo 11, e-mails, telefones e nomes) com suporte a tarjamento digital.</li>
                <li><b>Trilha de Auditoria Local:</b> Operações são registradas em SQLite WAL local com proteção de imutabilidade por triggers e referência de hash SHA-256 dos arquivos.</li>
            </ul>
        """)
        self.tabs.addTab(privacy_browser, "Privacidade e LGPD")

        # Aba 4: Suporte Técnico CGM
        support_browser = QTextBrowser()
        support_browser.setOpenExternalLinks(False)
        support_browser.setOpenLinks(False)
        support_browser.setHtml("""
            <h3>Suporte Técnico Institucional:</h3>
            <p><b>Assessoria de Dados e Gestão da Informação (ADG)</b><br>
            Auditoria-Geral / Subcontroladoria de Auditoria e Conformidade (SUBAC)<br>
            Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)</p>
            <p>Para dúvidas, reporte de problemas ou sugestões de melhoria em modelos de auditoria, entre em contato via chamado interno ou canal institucional.</p>
        """)
        self.tabs.addTab(support_browser, "Suporte Técnico CGM")

        # Aba 5: Licença e Avisos Legais (GNU AGPL v3 - Appropriate Legal Notices)
        license_browser = QTextBrowser()
        license_browser.setOpenExternalLinks(False)
        license_browser.setOpenLinks(False)
        license_browser.setHtml(f"""
            <h3>Licença e Avisos Legais — {APP_NAME} v{APP_VERSION}</h3>
            <p><b>Copyright (C) 2026 AUDSIS-ADG-SUBAC-Controladoria Geral do Município | Prefeitura da Cidade do Rio de Janeiro</b></p>
            <p>Este programa é software livre: você pode redistribuí-lo e/ou modificá-lo sob os termos da
            <b>GNU Affero General Public License</b> publicada pela Free Software Foundation, na versão 3 da Licença
            ou (a seu critério) qualquer versão posterior (<code>AGPL-3.0-or-later</code>).</p>
            <p><b>Ausência de Garantia:</b> Este programa é distribuído na esperança de que possa ser útil, mas
            <b>COMO ESTÁ, SEM NENHUMA GARANTIA</b>; sem uma garantia implícita de comercialização ou adequação a qualquer
            finalidade específica. Consulte a GNU Affero General Public License para mais detalhes.</p>
            <ul>
                <li><b>Texto integral da licença:</b> arquivo <code>LICENSE</code> na raiz da instalação/repositório ou em <code>https://www.gnu.org/licenses/</code>.</li>
                <li><b>Componentes de terceiros:</b> arquivo <code>THIRD_PARTY_NOTICES.md</code>.</li>
                <li><b>Código-fonte oficial:</b> <code>https://github.com/ADG-AUDISIS/AuditPDF</code>.</li>
                <li><b>Marcas e símbolos oficiais (Seção 7(e)):</b> esta licença não autoriza o uso de brasões, emblemas ou marcas institucionais da Prefeitura da Cidade do Rio de Janeiro ou da CGM-Rio para promover versões derivadas de terceiros.</li>
            </ul>
        """)
        self.tabs.addTab(license_browser, "Licença e Avisos Legais")

        layout.addWidget(self.tabs, stretch=1)

        # Botão Fechar
        btn_close = QPushButton("Fechar")
        btn_close.setMinimumHeight(34)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignRight)
