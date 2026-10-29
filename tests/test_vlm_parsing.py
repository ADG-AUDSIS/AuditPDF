"""
Testes unitários para parsing de saídas do VLM, codificação de imagens e controle de sessão VLM.
AuditPDF - CGM-Rio.
"""
import base64
import io
import numpy as np
import pytest
from PIL import Image

from src.core.memory_governor import MemoryGovernor
from src.engines.local_ai_engine import (
    VLMSession,
    VLMUnavailableError,
    encode_image_to_data_uri,
    parse_vlm_regions_json,
    strip_markdown_fences,
)
from src.engines.ocr.models import VlmRegion


class TestVlmParsing:
    """Valida o parser robusto de respostas estruturadas de detecção de regiões do VLM."""

    def test_parse_vlm_regions_json_fenced_markdown(self):
        """Converte coordenadas normalizadas [0-1000] para pixels na resolução 1000x800."""
        json_markdown = """```json
[
  {
    "bbox_2d": [100, 250, 500, 750],
    "label": "manuscrito"
  }
]
```"""
        image_w = 1000
        image_h = 800

        regions = parse_vlm_regions_json(json_markdown, image_width=image_w, image_height=image_h)

        assert len(regions) == 1
        reg = regions[0]
        assert isinstance(reg, VlmRegion)
        assert reg.label == "manuscrito"

        # 100 / 1000 * 1000 = 100.0
        # 250 / 1000 * 800  = 200.0
        # 500 / 1000 * 1000 = 500.0
        # 750 / 1000 * 800  = 600.0
        assert reg.bbox.x0 == 100.0
        assert reg.bbox.y0 == 200.0
        assert reg.bbox.x1 == 500.0
        assert reg.bbox.y1 == 600.0

    def test_parse_vlm_regions_json_dict_wrapper(self):
        """Suporta JSON envelopado em dict sob chaves 'regions' ou 'bboxes'."""
        raw_json = '{"regions": [{"bbox": [50, 50, 200, 200], "label": "stamp"}]}'
        regions = parse_vlm_regions_json(raw_json, image_width=1000, image_height=1000)
        assert len(regions) == 1
        assert regions[0].label == "carimbo"
        assert regions[0].bbox.x0 == 50.0
        assert regions[0].bbox.y0 == 50.0

    def test_parse_vlm_regions_json_malformed_returns_empty(self):
        """JSON malformado ou texto puro não lança exceção e retorna lista vazia."""
        assert parse_vlm_regions_json("Texto sem JSON algum", 1000, 800) == []
        assert parse_vlm_regions_json("{ chave_quebrada: [", 1000, 800) == []
        assert parse_vlm_regions_json("", 1000, 800) == []

    def test_strip_markdown_fences(self):
        """Remove cercas ``` e tags de linguagem no início e fim do texto."""
        fenced = "```markdown\nTexto limpo da página\n```"
        assert strip_markdown_fences(fenced) == "Texto limpo da página"

        fenced_txt = "```\nOutro texto\n```"
        assert strip_markdown_fences(fenced_txt) == "Outro texto"

        clean = "Texto sem cercas"
        assert strip_markdown_fences(clean) == "Texto sem cercas"


class TestVlmImageEncoding:
    """Valida codificação para Data URI base64 e redimensionamento para teto de megapixels."""

    def test_encode_large_image_resizes_preserving_aspect_ratio(self):
        """Imagem de 2000x2000 (4 MP) com max_megapixels=1.0 é reduzida mantendo 1:1."""
        large_img = np.zeros((2000, 2000, 3), dtype=np.uint8)
        data_uri, orig_w, orig_h = encode_image_to_data_uri(large_img, max_megapixels=1.0)

        assert orig_w == 2000
        assert orig_h == 2000
        assert data_uri.startswith("data:image/png;base64,")

        # Decodifica base64 para inspecionar dimensões reais geradas
        b64_data = data_uri.split(",", 1)[1]
        decoded_bytes = base64.b64decode(b64_data)
        result_img = Image.open(io.BytesIO(decoded_bytes))

        # A imagem resultante deve ter no máximo 1.000.000 de pixels (~1000x1000)
        assert result_img.width * result_img.height <= 1_000_000
        assert abs(result_img.width - result_img.height) <= 2  # Aspect ratio 1:1 mantido

    def test_encode_image_from_pil_and_bytes(self):
        """Aceita PIL Image e bytes em formato PNG."""
        pil_img = Image.new("RGB", (300, 200), color="blue")
        data_uri_pil, w, h = encode_image_to_data_uri(pil_img)
        assert w == 300 and h == 200
        assert data_uri_pil.startswith("data:image/png;base64,")

        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        bytes_data = buf.getvalue()
        data_uri_bytes, w_b, h_b = encode_image_to_data_uri(bytes_data)
        assert w_b == 300 and h_b == 200
        assert data_uri_bytes.startswith("data:image/png;base64,")


class TestVLMSessionAndMemory:
    """Valida guardrails de memória RAM e reserva dinâmica do modelo no MemoryGovernor."""

    def test_vlm_session_insufficient_ram_raises_vlm_unavailable(self, monkeypatch):
        """Quando a RAM livre do sistema é inferior ao requisito (5120 MB), levanta VLMUnavailableError."""
        monkeypatch.setattr(MemoryGovernor, "get_available_system_ram_mb", lambda: 2048.0)

        session = VLMSession(min_free_ram_mb=5120, require_available_ram=True)
        with pytest.raises(VLMUnavailableError) as exc_info:
            session.__enter__()

        assert "Memória RAM livre insuficiente" in str(exc_info.value)
        assert "2048 MB" in str(exc_info.value)

    def test_memory_governor_model_reservation_accounting(self, monkeypatch):
        """Reserva desconta de get_pipeline_rss_mb e release_model zera a reserva."""
        # Fixa o RSS do processo em 2500 MB para teste determinístico
        monkeypatch.setattr(MemoryGovernor, "get_current_rss_mb", lambda: 2500.0)

        # Inicialmente sem reserva
        MemoryGovernor.release_model()
        assert MemoryGovernor.get_reserved_model_mb() == 0.0
        assert MemoryGovernor.get_pipeline_rss_mb() == 2500.0

        # Reserva de 1500 MB pelo carregamento do VLM
        MemoryGovernor.reserve_model_mb(1500.0)
        assert MemoryGovernor.get_reserved_model_mb() == 1500.0
        # Pipeline RSS líquido: 2500 - 1500 = 1000 MB
        assert MemoryGovernor.get_pipeline_rss_mb() == 1000.0

        # Liberação do modelo restaura a reserva a zero
        MemoryGovernor.release_model()
        assert MemoryGovernor.get_reserved_model_mb() == 0.0
        assert MemoryGovernor.get_pipeline_rss_mb() == 2500.0
