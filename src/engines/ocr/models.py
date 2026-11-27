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
Modelos de dados tipados para o pipeline de OCR Híbrido (Tesseract 5 + VLM).
Define as estruturas fundamentais para representação geométrica (BBox),
hierarquia de elementos (palavras, linhas, blocos), decisões de roteamento
e resultados estruturados de páginas processadas.

AuditPDF - CGM-Rio.
"""
import math
from enum import Enum
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Any, Protocol, runtime_checkable


class OcrMode(str, Enum):
    """
    Modos de execução do motor de OCR Híbrido.
    - FAST: Execução ultra rápida apenas com Tesseract 5.
    - HYBRID: Tesseract 5 como base geométrica com intervenção do VLM
              em blocos incertos, rasuras e regiões manuscritas/órfãs.
    - ACCURATE: Geometria mapeada pelo Tesseract com transcrição e
                revisão integral de todos os blocos pelo VLM.
    """
    FAST = "fast"
    HYBRID = "hybrid"
    ACCURATE = "accurate"


@dataclass
class BBox:
    """
    Caixa delimitadora retangular em pixels no espaço de coordenadas da imagem.
    (x0, y0) representa o canto superior esquerdo e (x1, y1) o canto inferior direito.
    """
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        """Largura horizontal da caixa delimitadora."""
        return max(0.0, float(self.x1 - self.x0))

    @property
    def height(self) -> float:
        """Altura vertical da caixa delimitadora."""
        return max(0.0, float(self.y1 - self.y0))

    @property
    def area(self) -> float:
        """Área superficial total da caixa delimitadora em pixels quadrados."""
        return self.width * self.height

    def as_tuple(self) -> Tuple[float, float, float, float]:
        """Retorna as coordenadas como tupla (x0, y0, x1, y1)."""
        return (float(self.x0), float(self.y0), float(self.x1), float(self.y1))

    def iou(self, other: "BBox") -> float:
        """
        Calcula a métrica de Interseção sobre União (Intersection over Union - IoU)
        entre esta caixa e outra. Retorna valor float entre 0.0 (sem sobreposição) e 1.0.
        """
        inter_x0 = max(self.x0, other.x0)
        inter_y0 = max(self.y0, other.y0)
        inter_x1 = min(self.x1, other.x1)
        inter_y1 = min(self.y1, other.y1)

        inter_w = max(0.0, inter_x1 - inter_x0)
        inter_h = max(0.0, inter_y1 - inter_y0)
        inter_area = inter_w * inter_h

        if inter_area <= 0.0:
            return 0.0

        union_area = self.area + other.area - inter_area
        if union_area <= 0.0:
            return 0.0

        return float(inter_area / union_area)

    def union(self, other: "BBox") -> "BBox":
        """
        Retorna a menor caixa delimitadora que engloba conjuntamente esta caixa e a outra.
        """
        return BBox(
            x0=min(self.x0, other.x0),
            y0=min(self.y0, other.y0),
            x1=max(self.x1, other.x1),
            y1=max(self.y1, other.y1),
        )

    def expand(self, margin: float, max_w: float, max_h: float) -> "BBox":
        """
        Expande as margens da caixa com um valor constante (padding),
        respeitando os limites físicos [0, max_w] e [0, max_h] da imagem.
        """
        mw = max(0.0, float(max_w)) if math.isfinite(float(max_w)) else 0.0
        mh = max(0.0, float(max_h)) if math.isfinite(float(max_h)) else 0.0
        m = float(margin) if math.isfinite(float(margin)) else 0.0
        x0 = float(self.x0) if math.isfinite(float(self.x0)) else 0.0
        y0 = float(self.y0) if math.isfinite(float(self.y0)) else 0.0
        x1 = float(self.x1) if math.isfinite(float(self.x1)) else 0.0
        y1 = float(self.y1) if math.isfinite(float(self.y1)) else 0.0

        nx0 = max(0.0, min(mw, x0 - m))
        ny0 = max(0.0, min(mh, y0 - m))
        nx1 = max(nx0, min(mw, x1 + m))
        ny1 = max(ny0, min(mh, y1 + m))
        return BBox(x0=nx0, y0=ny0, x1=nx1, y1=ny1)


@dataclass
class OcrWord:
    """
    Menor unidade textual com localização espacial na página.
    """
    text: str
    bbox: BBox
    confidence: float  # Confiança percentual (0.0 a 100.0)
    line_index: int = 0  # Índice da linha pai dentro do bloco
    word_index: int = 0  # Índice ordinal da palavra dentro da linha
    source: str = "tesseract"  # Origem: "tesseract", "vlm_aligned", "vlm_interpolated", "vlm_orphan"


@dataclass
class OcrLine:
    """
    Linha de leitura horizontal composta por uma sequência de palavras alinhadas.
    """
    words: List[OcrWord]
    bbox: BBox
    line_index: int = 0

    @property
    def text(self) -> str:
        """Texto unificado da linha separado por espaços simples."""
        return " ".join(w.text for w in self.words if w.text.strip())

    @property
    def mean_confidence(self) -> float:
        """Confiança média aritmética das palavras contidas nesta linha."""
        if not self.words:
            return 0.0
        return float(sum(w.confidence for w in self.words) / len(self.words))


@dataclass
class OcrBlock:
    """
    Bloco semântico de texto (parágrafo, cabeçalho, tabela ou anotação).
    Representa a unidade primária de decisão para roteamento inteligente ao VLM.
    """
    block_id: int
    lines: List[OcrLine]
    bbox: BBox
    label: str = "impresso"  # "impresso", "manuscrito", "carimbo", "assinatura"
    is_orphan: bool = False  # Verdadeiro se detectado pelo VLM sem âncora no Tesseract
    routed_to_vlm: bool = False  # Se este bloco foi submetido à transcrição via VLM
    routing_reason: str = ""  # Motivo do roteamento (ex: "low_confidence", "manuscrito", "accurate_mode")
    vlm_raw_text: Optional[str] = None  # Texto bruto retornado pelo VLM antes do alinhamento
    guard_decision: str = "accepted"  # Decisão do guardrail de alucinação: "accepted", "fallback_tesseract"

    @property
    def words(self) -> List[OcrWord]:
        """Lista plana contendo todas as palavras de todas as linhas do bloco em ordem."""
        return [w for line in self.lines for w in line.words]

    @property
    def text(self) -> str:
        """Texto completo do bloco preservando as quebras de linha."""
        return "\n".join(line.text for line in self.lines if line.text.strip())

    @property
    def mean_confidence(self) -> float:
        """Média aritmética de confiança de todas as palavras contidas no bloco."""
        w_list = self.words
        if not w_list:
            return 0.0
        return float(sum(w.confidence for w in w_list) / len(w_list))

    def low_confidence_word_ratio(self, threshold: float = 60.0) -> float:
        """
        Calcula a proporção de palavras do bloco cuja confiança está abaixo do limiar.
        Retorna 1.0 caso o bloco não possua palavras.
        """
        w_list = self.words
        if not w_list:
            return 1.0
        low_count = sum(1 for w in w_list if w.confidence < threshold)
        return float(low_count / len(w_list))


@dataclass
class VlmRegion:
    """
    Região de interesse detectada visualmente pelo VLM na imagem inteira.
    Pode representar assinaturas, carimbos institucionais, manuscritos ou texto impresso.
    """
    bbox: BBox  # Coordenadas em pixels na imagem pré-processada
    label: str  # "manuscrito", "carimbo", "assinatura", "impresso"
    raw_bbox_norm: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # Coordenadas [0-1000] normalizadas


@dataclass
class PlacedWord:
    """
    Palavra posicionada e dimensionada no espaço vetorial PDF para injeção
    na camada de texto invisível (PDF pesquisável ISO 19005).
    """
    text: str
    rect_pdf: Tuple[float, float, float, float]  # (x0, y0, x1, y1) em pontos PDF (72 dpi)
    skew_angle_deg: float = 0.0  # Rotação residual da palavra em graus para renderização correta
    osd_rotation_deg: int = 0  # Rotação ortogonal OSD da página em graus (0, 90, 180, 270)
    confidence: float = 100.0  # Nível de confiança da palavra posicionada
    source: str = "tesseract"  # Origem do posicionamento e transcrição


@dataclass
class PageResult:
    """
    Resultado consolidado do processamento de OCR de uma página de documento.
    """
    page_number: int  # Número da página (1-based)
    skipped_existing_text: bool = False  # Verdadeiro se ignorada por já conter camada de texto vetorial
    is_blank: bool = False  # Verdadeiro se classificada como página em branco
    osd_rotation_deg: int = 0  # Ângulo de rotação ortogonal aplicado (0, 90, 180, 270)
    deskew_angle_deg: float = 0.0  # Ângulo de deskew compensado em graus decimais
    blocks: List[OcrBlock] = field(default_factory=list)  # Blocos reconhecidos e transcritos
    placed_words: List[PlacedWord] = field(default_factory=list)  # Palavras prontas para injeção no PDF
    markdown_text: str = ""  # Transcrição completa em formato legível Markdown


@runtime_checkable
class VlmProtocol(Protocol):
    """
    Protocolo de interface exigido para adaptadores de modelos de visão (VLM).
    Garante baixo acoplamento e suporte plugável a diferentes backends locais.
    """

    def locate_regions(self, image_rgb: Any) -> List[VlmRegion]:
        """
        Localiza caixas delimitadoras e classifica regiões de interesse na imagem da página.
        """
        ...

    def transcribe_crop(
        self,
        crop_rgb: Any,
        tesseract_hint: str = "",
        label: str = "impresso",
        rules_prompt: str = "",
        thinking_mode: bool = False,
        lang: str = "por",
    ) -> str:
        """
        Transcreve com alta precisão o texto contido em um recorte de imagem,
        utilizando dicas do Tesseract, idioma do documento e prompts de regras de conformidade.
        """
        ...
