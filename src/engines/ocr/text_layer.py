"""
Módulo de injeção de camada de texto OCR invisível em documentos PDF (Fase 2c).
Responsável por:
1. Mapeamento matemático de caixas delimitadoras (bounding boxes) da imagem
   pré-processada (binarizada, rotacionada via OSD e deskewed) de volta para o
   sistema de coordenadas de pontos tipográficos da página original do PDF.
2. Remoção cirúrgica e lossless de camadas prévias de texto invisível (render_mode=3)
   sem alterar ou recomprimir imagens e vetores gráficos originais.
3. Injeção de camada de texto invisível (render_mode=3) utilizando a fonte vetorial
   GlyphLessFont (resources/fonts/GlyphLessFont.ttf) com deformação horizontal
   (horizontal scaling / morph) e inclinação compensada.
4. Aplicação de metadados XMP de conformidade com a norma PDF/A-2b (ISO 19005-2).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional, Tuple

import fitz

# Importação dos modelos de dados do OCR com fallback defensivo para execução isolada
try:
    from src.engines.ocr.models import BBox, OcrBlock, OcrLine, OcrWord, PlacedWord
except ImportError:
    try:
        from .models import BBox, OcrBlock, OcrLine, OcrWord, PlacedWord
    except ImportError:
        from dataclasses import dataclass, field

        @dataclass
        class BBox:
            x0: float
            y0: float
            x1: float
            y1: float

        @dataclass
        class OcrWord:
            text: str
            bbox: BBox
            confidence: float = 1.0
            source: str = "tesseract"

        @dataclass
        class OcrLine:
            words: List[OcrWord] = field(default_factory=list)

        @dataclass
        class OcrBlock:
            lines: List[OcrLine] = field(default_factory=list)

        @dataclass
        class PlacedWord:
            text: str
            rect_pdf: Tuple[float, float, float, float]
            skew_angle_deg: float = 0.0
            confidence: float = 1.0
            source: str = "tesseract"

if TYPE_CHECKING:
    from src.engines.ocr.preprocess import PreparedPage

logger = logging.getLogger("AuditPDF.OCR.TextLayer")

# Resolução padrão do caminho da fonte GlyphLessFont
# A estrutura de diretórios esperada é: <PROJECT_ROOT>/resources/fonts/GlyphLessFont.ttf
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
GLYPHLESS_FONT_PATH = _PROJECT_ROOT / "resources" / "fonts" / "GlyphLessFont.ttf"
if not GLYPHLESS_FONT_PATH.is_file():
    _fallback_font = Path("resources/fonts/GlyphLessFont.ttf").resolve()
    if _fallback_font.is_file():
        GLYPHLESS_FONT_PATH = _fallback_font


def map_preprocessed_bbox_to_pdf_rect(
    page: fitz.Page,
    prep: "PreparedPage",
    bbox: BBox,
) -> Tuple[float, float, float, float]:
    """
    Converte coordenadas de uma bounding box (bbox) da imagem pré-processada
    para coordenadas de pontos tipográficos (points) no sistema de coordenadas
    visual da página original do PyMuPDF (fitz.Page).

    Lógica matemática e transformações de coordenadas:
    --------------------------------------------------
    1. Pré-processamento e Pixels Brutos:
       Durante o pré-processamento, a imagem bruta renderizada a partir do PDF
       (via `page.get_pixmap(dpi=prep.dpi)`) pode sofrer detecção de orientação
       (OSD - 90°, 180°, 270°) e alinhamento de inclinação (deskew).
       A chamada `prep.map_bbox_to_raw_pixels(bbox)` desfaz essas rotações e
       translações da etapa de pré-processamento, retornando as coordenadas
       `(rx0, ry0, rx1, ry1)` correspondentes aos pixels da imagem raster bruta.
       Se a página tiver sido escaneada de cabeça para baixo sem tag /Rotate no PDF,
       o OSD detecta e rotaciona 180°; aqui, `map_bbox_to_raw_pixels` mapeia o texto
       de volta para onde ele fisicamente se encontra na imagem original não-girada.

    2. Escala de Pixels para Pontos PDF (DPI scaling):
       No padrão PDF (ISO 32000), 1 polegada equivale exatamente a 72 pontos (points).
       Assim, se a imagem bruta foi renderizada com resolução `prep.dpi`:
           scale = 72.0 / float(prep.dpi)
       Multiplicando os pixels brutos por `scale`, obtemos o comprimento equivalente
       em pontos tipográficos.

    3. Sistema de Coordenadas do PyMuPDF e Rotação (/Rotate):
       No PyMuPDF (fitz), `page.rect` representa o retângulo delimitador da página
       já no espaço visual (com dimensões compatíveis com o pixmap gerado por
       `page.get_pixmap()`). Quando inserimos texto com `page.insert_text()`,
       as coordenadas recebidas operam diretamente sobre o espaço de visualização
       delimitado por `page.rect`. Somamos `page.rect.x0` e `page.rect.y0` para
       garantir suporte a páginas com origens deslocadas (ex: CropBox diferente de zero).

    4. Clamping e Validação Topológica:
       Garante que `x0 < x1` e `y0 < y1`, restringindo as coordenadas aos limites
       estritos de `page.rect` para prevenir retângulos degenerados ou fora da folha.

    :param page: Objeto `fitz.Page` da página original do PDF.
    :param prep: Objeto `PreparedPage` contendo parâmetros de DPI, deskew e mapeamento.
    :param bbox: Bounding box da palavra em pixels na imagem pré-processada.
    :return: Tupla (x0, y0, x1, y1) em pontos PDF visuais.
    """
    # 1. Desfaz as transformações de OSD e deskew para obter pixels na imagem bruta
    if hasattr(prep, "map_bbox_to_raw_pixels"):
        rx0, ry0, rx1, ry1 = prep.map_bbox_to_raw_pixels(bbox)
    elif isinstance(bbox, (tuple, list)) and len(bbox) == 4:
        rx0, ry0, rx1, ry1 = bbox[0], bbox[1], bbox[2], bbox[3]
    elif hasattr(bbox, "x0") and hasattr(bbox, "y0") and hasattr(bbox, "x1") and hasattr(bbox, "y1"):
        rx0, ry0, rx1, ry1 = bbox.x0, bbox.y0, bbox.x1, bbox.y1
    else:
        rx0, ry0, rx1, ry1 = 0.0, 0.0, 0.0, 0.0

    # Normaliza coordenadas garantindo ordem mínima e máxima
    rx_min, rx_max = min(float(rx0), float(rx1)), max(float(rx0), float(rx1))
    ry_min, ry_max = min(float(ry0), float(ry1)), max(float(ry0), float(ry1))

    # 2. Fator de conversão: pixels brutos -> pontos PDF (72 pt / polegada)
    dpi_val = float(getattr(prep, "dpi", 300) or 300)
    if dpi_val <= 0:
        dpi_val = 300.0
    scale = 72.0 / dpi_val

    # 3. Mapeamento para o sistema de coordenadas visual da página
    # page.rect no PyMuPDF reflete as dimensões visuais atuais da página
    rect = page.rect
    pdf_x0 = rx_min * scale + float(rect.x0)
    pdf_y0 = ry_min * scale + float(rect.y0)
    pdf_x1 = rx_max * scale + float(rect.x0)
    pdf_y1 = ry_max * scale + float(rect.y0)

    # 4. Clamping dentro dos limites físicos de page.rect
    p_x0, p_y0, p_x1, p_y1 = float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)
    pdf_x0 = max(p_x0, min(pdf_x0, p_x1))
    pdf_x1 = max(p_x0, min(pdf_x1, p_x1))
    pdf_y0 = max(p_y0, min(pdf_y0, p_y1))
    pdf_y1 = max(p_y0, min(pdf_y1, p_y1))

    # 5. Assegura dimensão mínima positiva não-nula (x0 < x1 e y0 < y1)
    if pdf_x1 <= pdf_x0:
        if pdf_x0 + 1.0 <= p_x1:
            pdf_x1 = pdf_x0 + 1.0
        elif pdf_x1 - 1.0 >= p_x0:
            pdf_x0 = pdf_x1 - 1.0
        else:
            pdf_x0 = p_x0
            pdf_x1 = p_x1

    if pdf_y1 <= pdf_y0:
        if pdf_y0 + 1.0 <= p_y1:
            pdf_y1 = pdf_y0 + 1.0
        elif pdf_y1 - 1.0 >= p_y0:
            pdf_y0 = pdf_y1 - 1.0
        else:
            pdf_y0 = p_y0
            pdf_y1 = p_y1

    return (float(pdf_x0), float(pdf_y0), float(pdf_x1), float(pdf_y1))


def build_placed_words(
    page: fitz.Page,
    prep: "PreparedPage",
    blocks: List[OcrBlock],
) -> List[PlacedWord]:
    """
    Percorre hierarquicamente a estrutura de blocos, linhas e palavras geradas
    pelo motor de OCR (Tesseract / VLM), converte a bounding box de cada palavra
    para coordenadas de pontos PDF e instancia objetos `PlacedWord`.

    :param page: Objeto `fitz.Page` da página do documento.
    :param prep: Objeto `PreparedPage` da página pré-processada.
    :param blocks: Lista de blocos `OcrBlock` contendo linhas e palavras reconhecidas.
    :return: Lista de objetos `PlacedWord` com coordenadas PDF prontas para escrita.
    """
    placed_words: List[PlacedWord] = []
    deskew_angle = float(getattr(prep, "deskew_angle_deg", 0.0) or 0.0)

    for block in blocks:
        lines = getattr(block, "lines", []) or []
        for line in lines:
            words = getattr(line, "words", []) or []
            for word in words:
                raw_text = getattr(word, "text", "")
                if not raw_text:
                    continue
                clean_text = raw_text.strip()
                if not clean_text:
                    continue

                bbox = getattr(word, "bbox", None)
                if bbox is None:
                    continue

                # Calcula as coordenadas PDF da palavra
                rect_pdf = map_preprocessed_bbox_to_pdf_rect(page, prep, bbox)
                confidence = float(getattr(word, "confidence", 1.0) or 1.0)
                source = str(getattr(word, "source", "tesseract") or "tesseract")

                placed_words.append(
                    PlacedWord(
                        text=clean_text,
                        rect_pdf=rect_pdf,
                        skew_angle_deg=deskew_angle,
                        confidence=confidence,
                        source=source,
                    )
                )

    return placed_words


def strip_existing_invisible_ocr_text(page: fitz.Page) -> int:
    """
    Remove de forma cirúrgica e estritamente lossless quaisquer spans de texto
    invisível (render_mode=3) preexistentes na página, preservando 100% das
    imagens originais, desenhos vetoriais e textos visíveis regulares.

    Contexto de Uso:
    ----------------
    Quando o usuário solicita `force_ocr=True` em um PDF que já sofreu OCR
    anterior (muitas vezes com baixa precisão ou caracteres corrompidos), a camada
    invisível anterior precisa ser eliminada para evitar textos duplicados ou
    fantasmas no leitor de PDF.

    Regra de Preservação Estrutural (Lossless):
    -------------------------------------------
    - `page.get_texttrace()` inspeciona diretamente os operadores gráficos de texto.
      No PyMuPDF, a propriedade `'type'` reflete o Text Rendering Mode do PDF:
      0 = Fill (texto visível padrão),
      1 = Stroke,
      2 = Fill then stroke,
      3 = Neither fill nor stroke (invisível / searchable OCR layer).
    - Para cada span com `type == 3`, adicionamos uma marca de anotação de redação
      (`page.add_redact_annot`).
    - Chamamos `page.apply_redactions()` com `images=fitz.PDF_REDACT_IMAGE_NONE` (0)
      e `graphics=fitz.PDF_REDACT_LINE_ART_NONE` (0), instruindo o MuPDF a remover
      apenas o texto indicado sem rasterizar nem deletar gráficos ou imagens de fundo.

    :param page: Objeto `fitz.Page` a ser saneado.
    :return: Número de spans invisíveis removidos.
    """
    try:
        traces = page.get_texttrace()
    except Exception as exc:
        logger.warning("Falha ao obter texttrace da página no PyMuPDF: %s", exc)
        return 0

    if not traces:
        return 0

    invisible_spans_count = 0
    for span in traces:
        # Verifica se o modo de renderização do span é 3 (Neither fill nor stroke)
        if span.get("type") == 3 and "bbox" in span:
            bbox_raw = span["bbox"]
            if bbox_raw:
                rect = fitz.Rect(bbox_raw)
                # Garante área não-nula para a anotação de redação
                if rect.width <= 0:
                    rect.x1 = rect.x0 + 1.0
                if rect.height <= 0:
                    rect.y1 = rect.y0 + 1.0

                page.add_redact_annot(rect)
                invisible_spans_count += 1

    if invisible_spans_count > 0:
        # Aplica a redação protegendo integralmente imagens e traçados vetoriais
        page.apply_redactions(
            images=fitz.PDF_REDACT_IMAGE_NONE,
            graphics=fitz.PDF_REDACT_LINE_ART_NONE,
        )

    return invisible_spans_count


def write_invisible_text_layer(
    page: fitz.Page,
    placed_words: List[PlacedWord],
    font_path: Optional[Path] = None,
) -> int:
    """
    Injeta a camada de texto invisível (`render_mode=3`) diretamente sobre a página
    original do PDF sem recodificar nem recomprimir as imagens da página (100% lossless).

    Mecânica tipográfica e geometria PDF:
    -------------------------------------
    1. Fonte GlyphLessFont:
       A fonte `GlyphLessFont.ttf` é uma fonte TrueType projetada especificamente
       para camadas de OCR pesquisáveis. Seus glifos não possuem desenho visual
       (contornos vazios), e quando combinada com `render_mode=3`, garante total
       invisibilidade sem interferir na renderização de imagens de alta resolução.
       Caso o arquivo não seja encontrado, utiliza a fonte padrão "helv" (Helvetica).

    2. Posicionamento e Linha de Base (Baseline):
       No sistema de coordenadas PDF, `page.insert_text(origin, ...)` posiciona o
       texto a partir da linha de base (baseline). O topo da caixa é `y0` e o fundo é `y1`.
       A linha de base fica ligeiramente acima do fundo para acomodar as pernas
       descendentes de caracteres como 'p', 'q', 'y', 'g' e 'j'.
       Utilizamos `origin = fitz.Point(x0, y1 - box_h * 0.15)`.

    3. Escala Horizontal (Horizontal Scaling / Morph):
       A largura de uma palavra na imagem escaneada (`box_w = x1 - x0`) geralmente
       não coincide com o comprimento natural do texto tipográfico medido em pontos.
       Calculamos a largura natural com `font_obj.text_length(text, fontsize=fontsize)`
       e determinamos o fator de escala horizontal `sx = box_w / natural_w`.
       Ajustamos a matriz `morph = (origin, mat)` com `mat = fitz.Matrix(sx, 1.0)`,
       esticando ou comprimindo o texto para coincidir milimetricamente com a
       palavra visual na imagem escaneada.

    4. Compensação de Inclinação (Skew):
       Se a página possuía inclinação original (`prep.deskew_angle_deg`), aplicamos
       uma rotação inversa `-skew_angle_deg` na matriz de transformação `mat`,
       permitindo que a seleção de texto e a ferramenta de busca do leitor PDF
       acompanhem com precisão a inclinação visual das linhas do documento.

    :param page: Objeto `fitz.Page` onde o texto invisível será injetado.
    :param placed_words: Lista de `PlacedWord` contendo textos e retângulos em pontos PDF.
    :param font_path: Caminho opcional para a fonte GlyphLessFont.ttf.
    :return: Quantidade de palavras inseridas com sucesso.
    """
    if not placed_words:
        return 0

    font_file = Path(font_path or GLYPHLESS_FONT_PATH)
    used_fontname = "helv"
    font_obj: Optional[fitz.Font] = None

    if font_file.is_file():
        try:
            candidate_font = fitz.Font(fontfile=str(font_file))
            if candidate_font.has_glyph(ord("A")) > 0:
                page.insert_font(fontname="GlyphLessFont", fontfile=str(font_file))
                font_obj = candidate_font
                used_fontname = "GlyphLessFont"
            else:
                # GlyphLessFont bruta (ex: 572 bytes) não possui tabela CMAP Unicode interna.
                # Utiliza 'helv' como padrão: render_mode=3 garante invisibilidade total
                # (ISO 32000-1 Tabela 106) e 'helv' preserva 100% da indexação Unicode e acentuação.
                logger.debug(
                    "Fonte %s não possui glifos mapeados em CMAP Unicode (has_glyph('A') == 0). "
                    "Utilizando fonte padrão 'helv' para garantir compatibilidade /ToUnicode.",
                    font_file,
                )
                font_obj = fitz.Font("helv")
                used_fontname = "helv"
        except Exception as exc:
            logger.warning(
                "Falha ao carregar fonte GlyphLessFont (%s): %s. Usando fallback 'helv'.",
                font_file,
                exc,
            )
            font_obj = fitz.Font("helv")
            used_fontname = "helv"
    else:
        logger.warning(
            "Fonte GlyphLessFont não encontrada em %s. Usando fallback 'helv'.",
            font_file,
        )
        font_obj = fitz.Font("helv")
        used_fontname = "helv"

    inserted_count = 0

    for word in placed_words:
        text = getattr(word, "text", "")
        if not text:
            continue
        clean_text = text.strip()
        if not clean_text:
            continue

        rect_pdf = getattr(word, "rect_pdf", None)
        if not rect_pdf or len(rect_pdf) != 4:
            continue

        x0, y0, x1, y1 = rect_pdf
        box_w = max(1.0, float(x1 - x0))
        box_h = max(1.0, float(y1 - y0))

        # Altura tipográfica aproximada baseada na altura da caixa delimitadora
        fontsize = max(1.0, box_h * 0.85)

        # Margem de segurança na borda direita para garantir que palavras consecutivas
        # com caixas adjacentes não colapsem sem espaço no leitor de PDF (MuPDF / Acrobat)
        right_margin = min(3.0, max(0.5, box_w * 0.10))
        max_allowed_w = max(0.5, box_w - right_margin)

        # Medição da largura natural do texto na fonte e tamanho selecionados
        try:
            natural_w = float(font_obj.text_length(clean_text, fontsize=fontsize))
        except Exception:
            natural_w = 0.0

        # Se a largura da caixa for restrita em relação ao texto, ajusta fontsize para
        # evitar que a palavra ultrapasse o limite horizontal e colapse o espaçamento no leitor
        if natural_w > max_allowed_w and natural_w > 0.01:
            fontsize = max(1.0, fontsize * (max_allowed_w / natural_w))
            try:
                natural_w = float(font_obj.text_length(clean_text, fontsize=fontsize))
            except Exception:
                pass

        # Cálculo do fator de escala horizontal para preenchimento controlado e contido na caixa
        target_w = min(max_allowed_w, natural_w) if natural_w > 0.01 else max_allowed_w
        if natural_w > 0.01:
            sx = target_w / natural_w
        else:
            sx = 1.0
        # Limita a uma faixa segura para evitar deformações desmedidas
        sx = max(0.1, min(sx, 10.0))

        # Origem na linha de base tipográfica (baseline)
        origin = fitz.Point(x0, y1 - box_h * 0.15)

        # Matriz de transformação geométrica (escala horizontal + rotação se inclinada)
        mat = fitz.Matrix(sx, 1.0)
        skew_angle = float(getattr(word, "skew_angle_deg", 0.0) or 0.0)
        if abs(skew_angle) >= 0.5:
            # Multiplicação matricial para aplicar rotação inversa da inclinação
            mat = mat * fitz.Matrix(-skew_angle)

        try:
            # Injeta o texto com render_mode=3 (nem preenchimento nem traço = invisível)
            page.insert_text(
                origin,
                clean_text,
                fontname=used_fontname,
                fontsize=fontsize,
                render_mode=3,
                morph=(origin, mat),
            )
            inserted_count += 1
        except Exception as exc:
            logger.debug("Falha ao inserir palavra invisível '%s': %s", clean_text, exc)

    return inserted_count


def apply_pdfa2b_metadata(doc: fitz.Document, title: str = "Documento AuditPDF") -> None:
    """
    Aplica metadados XMP de melhor esforço para conformidade com a norma PDF/A-2b
    (ISO 19005-2, parte 2, nível de conformidade B) diretamente na estrutura do documento.

    PDF/A-2b requer identificação explícita do schema `pdfaid`:
    - `pdfaid:part` = 2
    - `pdfaid:conformance` = B
    Juntamente com os metadados Dublin Core e atributos de produção institucional da CGM-Rio.

    :param doc: Objeto `fitz.Document` a receber os metadados.
    :param title: Título do documento para inclusão no pacote Dublin Core.
    """
    safe_title = (
        title.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )

    xmp_packet = f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
    <rdf:Description rdf:about=""
        xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"
        xmlns:dc="http://purl.org/dc/elements/1.1/"
        xmlns:pdf="http://ns.adobe.com/pdf/1.3/"
        xmlns:xmp="http://ns.adobe.com/xap/1.0/">
      <pdfaid:part>2</pdfaid:part>
      <pdfaid:conformance>B</pdfaid:conformance>
      <dc:title>
        <rdf:Alt>
          <rdf:li xml:lang="x-default">{safe_title}</rdf:li>
        </rdf:Alt>
      </dc:title>
      <pdf:Producer>AuditPDF CGM-Rio</pdf:Producer>
      <xmp:CreatorTool>AuditPDF OCR Híbrido</xmp:CreatorTool>
    </rdf:Description>
  </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""

    try:
        doc.set_xml_metadata(xmp_packet)
    except Exception as exc:
        logger.warning("Falha ao definir metadados XML XMP PDF/A-2b: %s", exc)

    try:
        doc.set_metadata({
            "title": title,
            "producer": "AuditPDF CGM-Rio",
            "creator": "AuditPDF OCR Híbrido",
        })
    except Exception as exc:
        logger.warning("Falha ao definir metadados de catálogo do PDF: %s", exc)
