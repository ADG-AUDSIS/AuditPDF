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
Modal de Documentação, Guia Didático de Uso, Atalhos de Teclado e Avisos Legais (help_modal).
AuditPDF - CGM-Rio.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QTabWidget, QTextBrowser, QVBoxLayout

from src.config.constants import APP_NAME, APP_VERSION
from src.ui.theme import get_theme_tokens


class HelpModal(QDialog):
    """Diálogo de ajuda didática, guia de ferramentas/modelos, atalhos, LGPD e licença."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("help-modal")
        self.setWindowTitle("Documentação e Ajuda — AuditPDF")
        self.setMinimumSize(620, 460)
        self.resize(760, 560)

        self._init_ui()

    @staticmethod
    def _make_browser(html_content: str) -> QTextBrowser:
        browser = QTextBrowser()
        browser.setOpenExternalLinks(False)
        browser.setOpenLinks(False)
        browser.setHtml(html_content)
        return browser

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Cabeçalho
        title = QLabel("Documentação e Guia de Uso")
        title.setObjectName("HelpModalTitle")
        layout.addWidget(title)

        sub = QLabel(
            "Guia prático para leitura inteligente (OCR com Tesseract + IA Visual VLM Local), "
            "transcrição e proteção de dados (LGPD)"
        )
        sub.setObjectName("HelpModalSubtitle")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        tokens = get_theme_tokens()
        tbl_border = tokens["@table-border@"]
        tbl_hdr_bg = tokens["@bg-elevated@"]
        tbl_hdr_fg = tokens["@text-primary@"]
        box_info_bg = tokens["@primary-soft@"]
        box_info_bd = tokens["@primary-border@"]
        box_warn_bg = tokens["@warning-soft@"]
        box_warn_bd = tokens["@warning-border@"]
        box_ok_bg = tokens["@success-soft@"]
        box_ok_bd = tokens["@success-border@"]
        muted_fg = tokens["@text-muted@"]

        # Abas de Conteúdo
        self.tabs = QTabWidget()

        # ------------------------------------------------------------------
        # Aba 1: Guia de Uso (Passo a Passo)
        # ------------------------------------------------------------------
        guide_html = f"""
            <h3>Como usar o AuditPDF em 4 passos simples</h3>
            <p>O <b>AuditPDF</b> transforma documentos digitalizados em PDFs pesquisáveis, transcreve páginas difíceis
            (como manuscritos e carimbos) e ajuda a ocultar dados pessoais (LGPD) — tudo <b>direto no seu computador</b>,
            sem precisar enviar arquivos para a internet.</p>

            <ol>
                <li><b>Abra um documento ou uma pasta inteira:</b>
                    <ul>
                        <li><b>Um arquivo:</b> arraste um <b>PDF</b>, uma <b>imagem</b> (PNG, JPG, TIFF, BMP, WEBP) ou
                        um arquivo <b>Markdown (.md)</b> para o centro da tela, ou clique em <i>Abrir Processo</i> (<b>Ctrl+O</b>).</li>
                        <li><b>Vários arquivos de uma vez (Lote):</b> clique em <i>Processar Pasta Inteira</i> ou arraste uma
                        pasta para a tela inicial. O programa processa todos os arquivos em sequência e mostra o status de cada um.</li>
                    </ul>
                </li>
                <li><b>Escolha a ferramenta na gaveta à direita:</b> clique em <b>OCR Inteligente</b>,
                <b>Transcrição com IA</b> ou <b>AuditNER &amp; LGPD</b>.</li>
                <li><b>Ajuste as opções (se precisar):</b> escolha se deseja processar <i>todas as páginas</i>,
                <i>apenas a folha atual</i> ou um <i>intervalo</i> (ex.: <code>1-5, 8</code>), e clique no botão laranja
                no rodapé da gaveta para iniciar.</li>
                <li><b>Confira e salve o resultado:</b> ao terminar, clique em <i>Abrir Arquivo</i> na notificação.
                Por padrão, o novo arquivo é salvo <b>na mesma pasta do original</b> (com um sufixo no nome, sem apagar
                seu documento original).</li>
            </ol>

            <div style="background-color: {box_info_bg}; border: 1px solid {box_info_bd}; padding: 10px; border-radius: 6px; margin-top: 8px;">
                <b>Conhecendo a tela do AuditPDF:</b>
                <ul style="margin-top: 4px; margin-bottom: 2px;">
                    <li><b>Barra Superior:</b> busca rápida (<b>Ctrl+K</b> / <b>Ctrl+F</b>), indicador <i>100% Offline</i>,
                    monitor de memória RAM e botão <i>Abrir Processo</i>.</li>
                    <li><b>Menu Esquerdo:</b> alterna entre <i>Início</i>, <i>Biblioteca</i> (arquivos abertos recentemente),
                    <i>Configurações</i> e esta <i>Ajuda</i>. No rodapé, mostra se o Tesseract e a IA local estão prontos.</li>
                    <li><b>Área Central:</b> exibe o documento aberto com controles de página, zoom e botão <i>Ver Grid</i>
                    (miniaturas de todas as folhas).</li>
                    <li><b>Gaveta Direita:</b> reúne o catálogo das 3 ferramentas e os parâmetros de cada uma.</li>
                </ul>
            </div>
        """
        self.tabs.addTab(self._make_browser(guide_html), "Guia de Uso")

        # ------------------------------------------------------------------
        # Aba 2: Ferramentas e Modelos de IA
        # ------------------------------------------------------------------
        tools_html = f"""
            <h3>1. OCR Inteligente Híbrido (PDF Pesquisável)</h3>
            <p>Deixa PDFs escaneados ou fotos prontos para <b>buscar palavras (Ctrl+F) e copiar texto</b>,
            mantendo a aparência original das páginas sem perda de qualidade (padrão PDF/A).</p>
            <p><b>Qual motor de reconhecimento escolher?</b> (passe o mouse sobre os botões na tela para lembrar):</p>
            <table border="1" cellpadding="6" style="border-collapse: collapse; border-color: {tbl_border}; width: 100%;">
                <tr style="background-color: {tbl_hdr_bg}; color: {tbl_hdr_fg};">
                    <th>Motor</th><th>Como funciona</th><th>Quando usar</th>
                </tr>
                <tr>
                    <td><b>Híbrido (IA)</b><br><span style="color: {muted_fg}; font-size: 11px;">Recomendado</span></td>
                    <td><b>Tesseract + IA Visual (VLM)</b></td>
                    <td>Uso geral: lê textos impressos com rapidez e aciona a IA só onde há manuscritos, carimbos ou partes borradas.</td>
                </tr>
                <tr>
                    <td><b>Rápido</b></td>
                    <td><b>Somente Tesseract 5</b></td>
                    <td>Documentos digitados ou escaneados nítidos, sem manuscritos — máxima velocidade e pouca RAM.</td>
                </tr>
                <tr>
                    <td><b>Precisão</b></td>
                    <td><b>IA Visual (VLM) prioritária</b></td>
                    <td>Digitalizações muito degradadas ou com muitos trechos manuscritos (mais lento, porém mais detalhado).</td>
                </tr>
            </table>

            <h3>2. Transcrição com IA (Texto Estruturado em Markdown)</h3>
            <p>Gera um arquivo de texto organizado (<code>.md</code>) com a transcrição fiel de despachos manuscritos,
            carimbos, notas fiscais e tabelas difíceis. Você pode ativar diretrizes automáticas (como preservar layout ou
            padronizar valores em R$) e escrever instruções extras no campo <i>Prompt Customizado</i>.</p>

            <h3>3. AuditNER &amp; LGPD (Localizar e Tarjar Dados Sensíveis)</h3>
            <p>Funciona em <b>2 etapas simples</b> para você revisar tudo antes de gerar o documento final:</p>
            <ol>
                <li><b>Etapa 1 — Mapear e Revisar:</b> escolha quais dados procurar (CPF, CNPJ, valores em R$, datas,
                processos, e-mail, telefone ou nomes) e clique em <b>Mapear Entidades</b>. Os itens aparecem destacados
                sobre a página. Você pode <b>remover</b> qualquer item que não queira tarjar, ativar
                <b>Desenhar Tarja Manual</b> para cobrir qualquer área livre na folha (inclusive imagens) e usar
                <b>Desfazer (Ctrl+Z)</b>.</li>
                <li><b>Etapa 2 — Exportar:</b> clique em <b>Gerar PDF Tarjado (LGPD)</b> para aplicar tarjas pretas
                permanentes (removendo o texto por baixo e ocultando parcialmente CPFs) e/ou em
                <b>Exportar Relatório Excel (.xlsx)</b> para salvar a planilha de conferência.</li>
            </ol>
            <p style="color: {muted_fg};"><i>Dica sobre validação de CPF/CNPJ:</i> deixe a opção
            <i>"Validar CPFs e CNPJs na regra da Receita"</i> <b>desmarcada</b> para proteção máxima na LGPD
            (inclui até CPFs com erro de leitura do OCR ou simulados); marque-a se quiser filtrar apenas números matematicamente válidos.</p>

            <h3>Qual modelo de IA local escolher?</h3>
            <table border="1" cellpadding="6" style="border-collapse: collapse; border-color: {tbl_border}; width: 100%;">
                <tr style="background-color: {tbl_hdr_bg}; color: {tbl_hdr_fg};">
                    <th>Modelo (em <code>models/</code>)</th><th>Melhor uso recomendado</th><th>Modo de Raciocínio (Thinking Mode)</th>
                </tr>
                <tr>
                    <td><b>NuExtract3</b></td>
                    <td><b>Recomendado para Transcrição com IA</b> (manuscritos, carimbos e páginas complexas).</td>
                    <td><b>Funciona melhor neste modelo.</b> Pode deixar marcado na Transcrição quando houver trechos difíceis.</td>
                </tr>
                <tr>
                    <td><b>Qwen3.5-4B</b></td>
                    <td><b>Recomendado para OCR Inteligente</b> (mais rápido e direto em blocos e carimbos).</td>
                    <td><b>Mantenha desmarcado</b> (desmarcado automaticamente na Transcrição para evitar cortes em páginas longas).</td>
                </tr>
            </table>
            <div style="background-color: {box_ok_bg}; border: 1px solid {box_ok_bd}; padding: 8px 10px; border-radius: 6px; margin-top: 8px;">
                <b>Liberdade de escolha:</b> ambos os modelos podem ser usados em qualquer ferramenta (OCR ou Transcrição).
                Em documentos apenas digitados (sem manuscrito), desmarcar o <i>Thinking Mode</i> deixa a transcrição mais rápida e direta.
                Para instalar novos modelos <code>.gguf</code>, copie-os para a pasta <code>models/</code> e clique em
                <b>Atualizar Pasta models/</b> nas Configurações.
            </div>
        """
        self.tabs.addTab(self._make_browser(tools_html), "Ferramentas e IA")

        # ------------------------------------------------------------------
        # Aba 3: Atalhos e Dicas Práticas
        # ------------------------------------------------------------------
        shortcuts_html = f"""
            <h3>Atalhos de Teclado</h3>
            <table border="1" cellpadding="6" style="border-collapse: collapse; border-color: {tbl_border}; width: 100%;">
                <tr style="background-color: {tbl_hdr_bg}; color: {tbl_hdr_fg};"><th>Atalho</th><th>Ação</th></tr>
                <tr><td><b>Ctrl + O</b></td><td>Abrir documento PDF, imagem ou Markdown</td></tr>
                <tr><td><b>Ctrl + P</b></td><td>Abrir a ferramenta OCR Inteligente (com documento aberto)</td></tr>
                <tr><td><b>Ctrl + I</b></td><td>Abrir a ferramenta Transcrição com IA (com documento aberto)</td></tr>
                <tr><td><b>Ctrl + K</b> ou <b>Ctrl + F</b></td><td>Focar na busca (filtra ferramentas ou pesquisa palavras no PDF aberto)</td></tr>
                <tr><td><b>F3</b> / <b>Shift + F3</b></td><td>Ir para a próxima ocorrência ou ocorrência anterior da busca</td></tr>
                <tr><td><b>Ctrl + +</b> / <b>Ctrl + -</b> / <b>Ctrl + 0</b></td><td>Aumentar, diminuir ou restaurar o zoom (100%)</td></tr>
                <tr><td><b>Ctrl + Z</b></td><td>Desfazer a última remoção ou tarja manual no AuditNER</td></tr>
                <tr><td><b>Esc</b></td><td>Voltar ao catálogo de ferramentas / sair do modo de tarja manual</td></tr>
            </table>

            <h3>Dicas Práticas do Dia a Dia</h3>
            <ul>
                <li><b>Salvar sempre na mesma pasta de destino:</b> abra <i>Configurações</i> (ícone de engrenagem) e,
                no card <b>Lotes e Destino de Exportação</b>, escolha uma pasta padrão. Todas as ferramentas e o
                Processamento em Lote passam a sugerir esse destino automaticamente.</li>
                <li><b>Documentos muito grandes (centenas de páginas):</b> o AuditPDF salva progresso automático
                (<i>checkpoint</i>) a cada 20 páginas. Se você pausar ou o computador desligar, ao reabrir o mesmo PDF
                o sistema pergunta se deseja continuar de onde parou.</li>
                <li><b>Computador com pouca memória RAM livre:</b> os modelos de IA local precisam de pelo menos 5 GB livres.
                Se não houver memória suficiente, o OCR alterna automaticamente para o motor <b>Rápido (Tesseract)</b> sem perder seu trabalho.</li>
                <li><b>Tema Claro ou Escuro:</b> alterne a qualquer momento em <i>Configurações → Aparência e Interface</i>.</li>
                <li><b>PDF protegido por senha:</b> ao abrir um arquivo individual, o programa solicita a senha.
                No Processamento em Lote, arquivos com senha são sinalizados na tabela e pulados sem travar a fila.</li>
            </ul>
        """
        self.tabs.addTab(self._make_browser(shortcuts_html), "Atalhos e Dicas")

        # ------------------------------------------------------------------
        # Aba 4: Privacidade e LGPD
        # ------------------------------------------------------------------
        privacy_html = f"""
            <h3>Privacidade por Padrão e Conformidade LGPD (Lei nº 13.709/2018)</h3>
            <p>O <b>AuditPDF</b> foi projetado para trabalhar com documentos sensíveis e processos administrativos
            com segurança máxima:</p>
            <ul>
                <li><b>100% Offline por Padrão:</b> nenhuma página, texto ou estatística é enviada para a internet.
                A barra superior exibe o selo verde <b>100% Offline</b> confirmando o isolamento.</li>
                <li><b>Processamento Local no Seu Computador:</b> tanto o Tesseract OCR quanto os modelos de IA visual
                local (VLM em <code>models/</code>, como <b>NuExtract3</b> e <b>Qwen3.5-4B</b>) rodam inteiramente na sua máquina.</li>
                <li><b>Uso Opcional de API Externa (Nuvem):</b> vem <b>travado de fábrica</b>. Só pode ser ativado se você
                destravar manualmente em <i>Configurações</i>, informar sua própria chave (guardada criptografada no cofre do
                sistema operacional) e aceitar o <b>Termo de Consentimento</b> antes do envio de documentos.</li>
                <li><b>Tarjamento Permanente (LGPD):</b> no AuditNER, as tarjas pretas apagam tanto a imagem quanto o texto
                por baixo do PDF (impedindo copiar/colar os dados ocultados), e os relatórios Excel já mascaram dados pessoais por padrão.</li>
                <li><b>Trilha de Auditoria Local:</b> todas as operações ficam registradas no banco local (acessível em
                <i>Configurações → Ver Trilha de Auditoria SQLite</i>) com data, arquivo e assinatura digital SHA-256.</li>
            </ul>
            <div style="background-color: {box_warn_bg}; border: 1px solid {box_warn_bd}; padding: 8px 10px; border-radius: 6px; margin-top: 8px;">
                <b>Importante:</b> nunca envie documentos com dados pessoais sensíveis ou sigilosos para APIs externas em nuvem.
                Para esses casos, mantenha sempre marcada a trava <b>Modo 100% Offline</b> nas Configurações.
            </div>
        """
        self.tabs.addTab(self._make_browser(privacy_html), "Privacidade e LGPD")

        # ------------------------------------------------------------------
        # Aba 5: Licença e Avisos Legais (GNU AGPL v3 - Appropriate Legal Notices)
        # ------------------------------------------------------------------
        license_html = f"""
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
        """
        self.tabs.addTab(self._make_browser(license_html), "Licença e Avisos Legais")

        layout.addWidget(self.tabs, stretch=1)

        # Botão Fechar
        btn_close = QPushButton("Fechar")
        btn_close.setMinimumHeight(34)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignRight)
