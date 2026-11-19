"""
Motor de IA Local Especialista Sob Demanda (Tier 2 — llama-cpp / Qwen2.5-VL / Qwen3-VL GGUF).
Opera 100% offline com alocação e desalocação dinâmica de RAM (SAD v1.0 / RF09 / RNF01 / RNF03).
AuditPDF - CGM-Rio.
"""
import os
import gc
import io
import json
import re
import base64
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple, Union

import numpy as np
from PIL import Image

from src.config.constants import (
    BATCH_SIZE,
    RAM_HARD_LIMIT_MB,
    VLM_MIN_FREE_RAM_MB,
    VLM_OVERHEAD_RAM_MB,
    VLM_CTX,
    resolve_model_path,
    resolve_mmproj_path,
)
from src.core.memory_governor import MemoryGovernor
from src.db.repository import get_active_prompt_rules
from src.engines.ocr.models import BBox, VlmRegion

logger = logging.getLogger("AuditPDF.LocalAIEngine")


class VLMUnavailableError(RuntimeError):
    """
    Lançada quando a infraestrutura de IA Local (pesos GGUF, projetor multimodal mmproj,
    biblioteca llama_cpp ou memória RAM disponível) não está em condições operacionais.
    """
    pass


# ==============================================================================
# Funções Auxiliares Puras (Prontas para Testes Unitários Sem Modelo Carregado)
# ==============================================================================


def get_document_language_spec(lang: str = "por") -> Tuple[str, str]:
    """
    Resolve o nome do idioma em inglês (para prompts de sistema) e o marcador
    de trecho ilegível correspondente ao idioma do documento ('por' ou 'eng').
    """
    code = (lang or "por").strip().lower()
    if code in ("eng", "en", "english"):
        return ("English", "[illegible]")
    if code in ("por", "pt", "pt-br", "portuguese"):
        return ("Brazilian Portuguese (pt-BR)", "[ilegível]")
    return (code, "[illegible]")


def encode_image_to_data_uri(
    image_input: Union[bytes, np.ndarray, Image.Image],
    max_megapixels: float = 1.0,
) -> Tuple[str, int, int]:
    """
    Codifica imagem para Data URI base64 no formato data:image/png;base64,...
    
    Aceita bytes (PNG/JPEG), numpy.ndarray (RGB ou BGR) ou PIL.Image.Image.
    Redimensiona proporcionalmente mantendo o aspect ratio se width * height
    ultrapassar max_megapixels * 1.000.000, reduzindo o consumo de tokens visuais.
    
    Retorna:
        Tuple[str, int, int]: (data_uri, orig_width, orig_height)
        onde orig_width e orig_height são as dimensões originais da imagem de entrada.
    """
    if isinstance(image_input, bytes):
        pil_img = Image.open(io.BytesIO(image_input))
        pil_img.load()
    elif isinstance(image_input, np.ndarray):
        # Converte matriz numpy (assumindo RGB por padrão ou monocromático)
        if len(image_input.shape) == 2:
            pil_img = Image.fromarray(image_input).convert("RGB")
        elif len(image_input.shape) == 3:
            pil_img = Image.fromarray(image_input)
            if pil_img.mode != "RGB":
                pil_img = pil_img.convert("RGB")
        else:
            raise ValueError(f"Dimensão de matriz de imagem não suportada: {image_input.shape}")
    elif isinstance(image_input, Image.Image):
        pil_img = image_input
        if pil_img.mode != "RGB":
            pil_img = pil_img.convert("RGB")
    else:
        raise TypeError(f"Tipo de entrada não suportado para imagem: {type(image_input)}")

    orig_width, orig_height = pil_img.size

    # Controle de resolução e tokens de visão via redimensionamento LANCZOS
    total_pixels = orig_width * orig_height
    max_pixels = int(max_megapixels * 1_000_000)
    if total_pixels > max_pixels and total_pixels > 0:
        scale = (max_pixels / float(total_pixels)) ** 0.5
        new_w = max(1, int(round(orig_width * scale)))
        new_h = max(1, int(round(orig_height * scale)))
        pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    b64_str = base64.b64encode(buf.getvalue()).decode("utf-8")
    data_uri = f"data:image/png;base64,{b64_str}"
    return data_uri, orig_width, orig_height


def parse_vlm_regions_json(
    raw_response: str,
    image_width: int,
    image_height: int,
) -> List[VlmRegion]:
    """
    Interpreta a saída textual de detecção do VLM e extrai as caixas delimitadoras.
    Converte as coordenadas normalizadas (0 a 1000 padrão Qwen-VL) para pixels reais da imagem.
    
    Tolerante a cercas Markdown (```json ... ```), texto explicativo antes ou depois
    e variações de estrutura JSON (lista de dicts ou dict com chave 'regions'/'bboxes').
    
    Retorna lista de instâncias de VlmRegion. Em caso de erro de sintaxe JSON,
    emite aviso de log e retorna lista vazia sem levantar exceções.
    """
    if not raw_response or not raw_response.strip():
        return []

    clean_text = raw_response.strip()
    parsed_data = None

    # 1. Tentativa de parsing direto
    try:
        parsed_data = json.loads(clean_text)
    except Exception:
        pass

    # 2. Tentativa por extração de blocos cercados por ```json ou ```
    if parsed_data is None and "```" in clean_text:
        matches = re.findall(r"```(?:json)?\s*([\s\S]*?)\s*```", clean_text, re.IGNORECASE)
        for block in matches:
            try:
                parsed_data = json.loads(block.strip())
                if parsed_data is not None:
                    break
            except Exception:
                continue

    # 3. Tentativa por extração baseada nos delimitadores [ ... ] e { ... }
    if parsed_data is None:
        first_bracket = clean_text.find("[")
        last_bracket = clean_text.rfind("]")
        first_brace = clean_text.find("{")
        last_brace = clean_text.rfind("}")

        candidates = []
        if first_bracket != -1 and last_bracket != -1 and first_bracket < last_bracket:
            candidates.append(clean_text[first_bracket : last_bracket + 1])
        if first_brace != -1 and last_brace != -1 and first_brace < last_brace:
            candidates.append(clean_text[first_brace : last_brace + 1])

        # Prioriza o trecho mais abrangente
        candidates.sort(key=len, reverse=True)
        for cand in candidates:
            try:
                parsed_data = json.loads(cand)
                if parsed_data is not None:
                    break
            except Exception:
                continue

    # 4. Recuperação tolerante caso o array [ seja truncado no fim antes do fechamento ]
    if parsed_data is None:
        first_bracket = clean_text.find("[")
        last_brace = clean_text.rfind("}")
        if first_bracket != -1 and last_brace != -1 and last_brace > first_bracket:
            try:
                cand = clean_text[first_bracket : last_brace + 1] + "]"
                parsed_data = json.loads(cand)
            except Exception:
                pass

    # 5. Recuperação de múltiplos objetos JSON {...} válidos já fechados caso o array tenha sido truncado
    if parsed_data is None:
        recovered = []
        for obj_match in re.finditer(r"\{[^{}]*\}", clean_text):
            try:
                obj = json.loads(obj_match.group(0))
                if isinstance(obj, dict) and ("bbox_2d" in obj or "bbox" in obj):
                    recovered.append(obj)
            except Exception:
                continue
        if recovered:
            parsed_data = recovered

    if parsed_data is None:
        logger.warning(
            f"Resposta do VLM não pôde ser interpretada como JSON estruturado: {clean_text[:120]}..."
        )
        return []

    # Extração tolerante da lista de itens
    items: List[Dict[str, Any]] = []
    if isinstance(parsed_data, list):
        items = parsed_data
    elif isinstance(parsed_data, dict):
        for key in ("regions", "bboxes", "items", "boxes", "objects", "results"):
            if key in parsed_data and isinstance(parsed_data[key], list):
                items = parsed_data[key]
                break
        else:
            if "bbox_2d" in parsed_data or "bbox" in parsed_data:
                items = [parsed_data]

    regions: List[VlmRegion] = []
    w_float = float(image_width)
    h_float = float(image_height)

    for item in items:
        if not isinstance(item, dict):
            continue

        raw_bbox = item.get("bbox_2d") or item.get("bbox")
        if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
            continue

        try:
            x1, y1, x2, y2 = [float(v) for v in raw_bbox]
        except (ValueError, TypeError):
            continue

        # Conversão de escala normalizada para coordenadas em pixels da imagem
        max_coord = max(abs(x1), abs(y1), abs(x2), abs(y2))
        if max_coord <= 1.0 and max_coord > 0.0:
            # Escala decimal [0.0, 1.0]
            px0 = x1 * w_float
            py0 = y1 * h_float
            px1 = x2 * w_float
            py1 = y2 * h_float
        elif max_coord <= 1000.0:
            # Padrão nativo Qwen-VL [0, 1000]
            px0 = (x1 / 1000.0) * w_float
            py0 = (y1 / 1000.0) * h_float
            px1 = (x2 / 1000.0) * w_float
            py1 = (y2 / 1000.0) * h_float
        else:
            # Coordenadas já expressas em pixels absolutos
            px0 = x1
            py0 = y1
            px1 = x2
            py1 = y2

        # Clamping aos limites físicos da imagem
        px0 = max(0.0, min(w_float, px0))
        py0 = max(0.0, min(h_float, py0))
        px1 = max(0.0, min(w_float, px1))
        py1 = max(0.0, min(h_float, py1))

        # Garante consistência geométrica onde px0 < px1 e py0 < py1
        min_x = min(px0, px1)
        max_x = max(px0, px1)
        min_y = min(py0, py1)
        max_y = max(py0, py1)

        # Descarta regiões degeneradas sem área válida
        if (max_x - min_x) < 1.0 or (max_y - min_y) < 1.0:
            continue

        # Normalização institucional de labels documentais
        raw_label = str(item.get("label", "")).strip().lower()
        if any(token in raw_label for token in ("manuscrit", "handwrit", "anota", "cursiv")):
            norm_label = "manuscrito"
        elif any(token in raw_label for token in ("carimb", "stamp", "selo")):
            norm_label = "carimbo"
        elif any(token in raw_label for token in ("assinat", "signat", "rubric")):
            norm_label = "assinatura"
        else:
            norm_label = "impresso"

        region = VlmRegion(
            bbox=BBox(x0=min_x, y0=min_y, x1=max_x, y1=max_y),
            label=norm_label,
            raw_bbox_norm=(float(x1), float(y1), float(x2), float(y2)),
        )
        regions.append(region)

    return regions


def strip_thinking_content(text: str, thinking_mode: bool = False) -> str:
    """
    Remove conteúdo de raciocínio intermediário (<think>...</think>) gerado por modelos VLM.
    Trata casos de fechamento normal, tags residuais e truncamento antes do fechamento de </think>.
    """
    if not text:
        return ""

    # Se thinking_mode está ativo mas nem </think> foi emitido, a geração truncou no pensamento pré-preenchido.
    if thinking_mode and "</think>" not in text:
        logger.warning("Inferência interrompida/truncada antes da conclusão do bloco </think>.")
        return ""

    result = text

    # Remove blocos completos <think>...</think>
    if "<think>" in result and "</think>" in result:
        result = re.sub(r"<think>[\s\S]*?</think>", "", result)

    # Se ainda houver </think> (ex: <think> constava no prompt de inicialização do assistente)
    if "</think>" in result:
        result = result.rsplit("</think>", 1)[-1]

    # Se ainda houver <think> aberto sem fechamento (truncamento)
    if "<think>" in result:
        logger.warning("Resposta truncada antes do fechamento da tag </think>.")
        result = re.sub(r"<think>[\s\S]*$", "", result)

    # Limpeza de quaisquer tags residuais órfãs, tokens especiais e delimitadores NuExtract
    result = re.sub(r"</?think>", "", result)
    result = re.sub(r"<\|im_end\|>|<\|endoftext\|>|<\|im_start\|>|<\|vision_start\|>|<\|vision_end\|>|<\|image_pad\|>", "", result)
    result = re.sub(r"【(?:document|template|instructions|examples?|example_input|example_output|previous_output|task)_(?:start|end)】", "", result)
    result = re.sub(r"【task[^】]*】", "", result)

    return result.strip()


def strip_forbidden_crop_tags(text: str) -> str:
    """
    Higieniza tags HTML e marcações estruturadas proibidas em transcrições de recorte (transcribe_crop).
    Converte quebras <br> em nova linha e expurga tags <table>, <figure>, <img>.
    """
    if not text:
        return ""
    # Converte quebras HTML em quebras de linha reais
    res = re.sub(r"(?i)<br\s*/?>", "\n", text)
    # Remove tags de figuras e imagens
    res = re.sub(r"(?i)<figure\b[^>]*>[\s\S]*?</figure>", "", res)
    res = re.sub(r"(?i)<(?:img|figure)\b[^>]*>", "", res)
    # Remove tags de tabela preservando o conteúdo textual interno
    res = re.sub(r"(?i)</?(?:table|tbody|thead|tfoot|tr|td|th)\b[^>]*>", " ", res)
    # Remove múltiplos espaços horizontais repetidos
    res = re.sub(r"[ \t]+", " ", res)
    return res.strip()


def strip_forbidden_doc_tags(text: str) -> str:
    """
    Expurga tags <figure> e <img> proibidas pelas diretrizes institucionais da CGM-Rio.
    """
    if not text:
        return ""
    res = re.sub(r"(?i)<figure\b[^>]*>[\s\S]*?</figure>", "", text)
    res = re.sub(r"(?i)<(?:img|figure)\b[^>]*>", "", res)
    return res.strip()


def strip_markdown_fences(text: str) -> str:
    """
    Remove cercas de bloco de código markdown (```markdown, ```text, ```)
    presentes no início e término do texto transcrito pelo modelo.
    """
    if not text:
        return ""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        first_newline = cleaned.find("\n")
        if first_newline != -1:
            cleaned = cleaned[first_newline + 1 :]
        else:
            cleaned = ""
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    return cleaned.strip()


# ==============================================================================
# Sessão Multimodal VLM (Context Manager de Carregamento Único por Job)
# ==============================================================================


class VLMSession:
    """
    Gerenciador de ciclo de vida do modelo VLM local.
    Implementa o protocolo VlmProtocol e Context Manager para assegurar que os pesos
    pesados do modelo sejam carregados uma única vez por lote de páginas e liberados
    incondicionalmente ao término da operação.
    """

    def __init__(
        self,
        model_path: Optional[Union[str, Path]] = None,
        mmproj_path: Optional[Union[str, Path]] = None,
        acceleration: Optional[str] = None,
        n_ctx: Optional[int] = None,
        min_free_ram_mb: float = VLM_MIN_FREE_RAM_MB,
        require_available_ram: bool = True,
    ):
        if not model_path:
            from src.config.settings import settings
            model_path = getattr(settings, "selected_model_path", "") or None
        self.model_path = resolve_model_path(model_path)
        self.mmproj_path = Path(mmproj_path) if mmproj_path else resolve_mmproj_path(self.model_path)
        if acceleration is None:
            from src.config.settings import settings
            raw_accel = getattr(settings, "vlm_acceleration", "auto") or "auto"
        else:
            raw_accel = acceleration
        norm_accel = str(raw_accel).strip().lower()
        self.acceleration = norm_accel if norm_accel in ("auto", "cpu", "gpu") else "auto"
        if n_ctx is None:
            from src.config.settings import settings
            self.n_ctx = int(getattr(settings, "vlm_ctx_size", VLM_CTX) or VLM_CTX)
        else:
            self.n_ctx = int(n_ctx)
        self.min_free_ram_mb = min_free_ram_mb
        self.require_available_ram = require_available_ram

        self.model: Any = None
        self.chat_handler: Any = None
        self._reserved_mb: float = 0.0

    @staticmethod
    def detect_gpu_support() -> bool:
        """
        Detecta se a biblioteca llama-cpp-python instalada possui suporte a offload via GPU.
        """
        try:
            import llama_cpp
            if hasattr(llama_cpp, "llama_backend_init"):
                try:
                    llama_cpp.llama_backend_init()
                except Exception:
                    pass
            if hasattr(llama_cpp, "llama_supports_gpu_offload"):
                return bool(llama_cpp.llama_supports_gpu_offload())
            if hasattr(llama_cpp, "llama_print_system_info"):
                raw_info = llama_cpp.llama_print_system_info()
                info_str = (
                    raw_info.decode("utf-8", errors="ignore")
                    if isinstance(raw_info, (bytes, bytearray))
                    else str(raw_info)
                ).upper()
                return any(
                    flag in info_str
                    for flag in ("CUDA = 1", "VULKAN = 1", "METAL = 1", "SYCL = 1", "HIPBLAS = 1")
                )
            return False
        except Exception:
            return False

    @classmethod
    def resolve_effective_acceleration(
        cls,
        acceleration: Optional[str] = None,
    ) -> Tuple[str, int, bool]:
        """
        Resolve o modo efetivo de aceleração ('auto', 'cpu', 'gpu'),
        o valor de n_gpu_layers (-1 para GPU ou 0 para CPU) e a disponibilidade de GPU.
        """
        if acceleration is None:
            from src.config.settings import settings
            raw_accel = getattr(settings, "vlm_acceleration", "auto") or "auto"
        else:
            raw_accel = acceleration
        accel_mode = str(raw_accel).strip().lower()
        if accel_mode not in ("auto", "cpu", "gpu"):
            accel_mode = "auto"

        gpu_supported = cls.detect_gpu_support()
        if accel_mode == "cpu":
            return ("cpu", 0, gpu_supported)
        if accel_mode == "gpu":
            return ("gpu", -1 if gpu_supported else 0, gpu_supported)
        return ("auto", -1 if gpu_supported else 0, gpu_supported)

    @staticmethod
    def estimate_model_ram_mb(
        model_path: Path,
        mmproj_path: Path,
        default_min_mb: float = VLM_MIN_FREE_RAM_MB,
    ) -> float:
        """
        Estima dinamicamente a RAM mínima livre necessária a partir do tamanho real
        dos arquivos GGUF em disco + overhead de KV cache e tensores de visão.
        Preserva `default_min_mb` caso os arquivos sejam ausentes ou placeholders de teste (< 10 MB).
        """
        try:
            if model_path.is_file() and mmproj_path.is_file():
                total_bytes = model_path.stat().st_size + mmproj_path.stat().st_size
                if total_bytes > 10 * 1024 * 1024:
                    files_mb = total_bytes / (1024.0 * 1024.0)
                    return round(files_mb * 1.20 + float(VLM_OVERHEAD_RAM_MB), 1)
        except Exception:
            pass
        return float(default_min_mb)

    @classmethod
    def check_availability(
        cls,
        model_path: Optional[Union[str, Path]] = None,
        mmproj_path: Optional[Union[str, Path]] = None,
        min_free_ram_mb: float = VLM_MIN_FREE_RAM_MB,
        acceleration: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Verifica a prontidão da estação de trabalho para execução do motor VLM local.
        Retorna dicionário estruturado para consumo pela interface gráfica e pelo orquestrador.
        """
        if not model_path:
            from src.config.settings import settings
            model_path = getattr(settings, "selected_model_path", "") or None
        m_path = resolve_model_path(model_path)
        has_valid_model_path = bool(m_path and str(m_path) not in ("", "."))
        p_path = Path(mmproj_path) if mmproj_path else (resolve_mmproj_path(m_path) if has_valid_model_path else Path(""))
        model_exists = has_valid_model_path and m_path.is_file()
        mmproj_exists = bool(p_path and str(p_path) not in ("", ".")) and p_path.is_file()
        free_ram_mb = MemoryGovernor.get_available_system_ram_mb()
        accel_mode, n_gpu_layers, gpu_supported = cls.resolve_effective_acceleration(acceleration)
        effective_device = "gpu" if n_gpu_layers != 0 else "cpu"

        effective_min_ram = (
            cls.estimate_model_ram_mb(m_path, p_path, min_free_ram_mb)
            if float(min_free_ram_mb) == float(VLM_MIN_FREE_RAM_MB)
            else float(min_free_ram_mb)
        )

        llama_installed = False
        try:
            import llama_cpp  # noqa: F401
            llama_installed = True
        except ImportError:
            pass

        if not llama_installed:
            return {
                "available": False,
                "model_exists": model_exists,
                "mmproj_exists": mmproj_exists,
                "free_ram_mb": free_ram_mb,
                "required_ram_mb": effective_min_ram,
                "gpu_supported": gpu_supported,
                "acceleration": accel_mode,
                "effective_device": effective_device,
                "reason": "Biblioteca llama_cpp não está instalada no ambiente.",
            }

        if not model_exists or not mmproj_exists:
            if not has_valid_model_path:
                reason = "Nenhum modelo VLM (.gguf) localizado na pasta models/."
            else:
                missing = []
                if not model_exists:
                    missing.append(f"modelo ({m_path.name})")
                if not mmproj_exists:
                    missing.append(f"projetor visual ({p_path.name})")
                reason = f"Arquivos GGUF ausentes: {', '.join(missing)}."
            return {
                "available": False,
                "model_exists": model_exists,
                "mmproj_exists": mmproj_exists,
                "free_ram_mb": free_ram_mb,
                "required_ram_mb": effective_min_ram,
                "gpu_supported": gpu_supported,
                "acceleration": accel_mode,
                "effective_device": effective_device,
                "reason": reason,
            }

        if free_ram_mb < effective_min_ram:
            return {
                "available": False,
                "model_exists": model_exists,
                "mmproj_exists": mmproj_exists,
                "free_ram_mb": free_ram_mb,
                "required_ram_mb": effective_min_ram,
                "gpu_supported": gpu_supported,
                "acceleration": accel_mode,
                "effective_device": effective_device,
                "reason": f"Memória RAM livre insuficiente ({free_ram_mb:.0f} MB < {effective_min_ram:.0f} MB).",
            }

        return {
            "available": True,
            "model_exists": model_exists,
            "mmproj_exists": mmproj_exists,
            "free_ram_mb": free_ram_mb,
            "required_ram_mb": effective_min_ram,
            "gpu_supported": gpu_supported,
            "acceleration": accel_mode,
            "effective_device": effective_device,
            "reason": "Pronto para inferência multimodal.",
        }

    def __enter__(self) -> "VLMSession":
        """
        Carrega o modelo GGUF e o projetor mmproj na memória, medindo o delta RSS
        e registrando a reserva no MemoryGovernor.
        """
        # 1. Validação da presença do llama-cpp
        try:
            import llama_cpp  # noqa: F401
        except ImportError as e:
            raise VLMUnavailableError("Biblioteca llama_cpp não está instalada no ambiente.") from e

        # 2. Validação da presença dos binários de pesos
        if (
            not self.model_path
            or str(self.model_path) in ("", ".")
            or not self.model_path.is_file()
            or not self.mmproj_path
            or str(self.mmproj_path) in ("", ".")
            or not self.mmproj_path.is_file()
        ):
            raise VLMUnavailableError(
                f"Pesos do modelo VLM ({self.model_path}) ou projetor multimodal ({self.mmproj_path}) não encontrados."
            )

        # 3. Validação adaptativa de RAM livre no sistema conforme tamanho do GGUF
        free_ram = MemoryGovernor.get_available_system_ram_mb()
        effective_min_ram = (
            self.estimate_model_ram_mb(self.model_path, self.mmproj_path, self.min_free_ram_mb)
            if float(self.min_free_ram_mb) == float(VLM_MIN_FREE_RAM_MB)
            else float(self.min_free_ram_mb)
        )
        if self.require_available_ram and free_ram < effective_min_ram:
            raise VLMUnavailableError(
                f"Memória RAM livre insuficiente ({free_ram:.0f} MB < {effective_min_ram:.0f} MB)."
            )

        # 4. Medição de consumo de memória pré-carregamento
        rss_before = MemoryGovernor.get_current_rss_mb()

        # 5. Instanciação do ChatHandler multimodal (MTMDChatHandler com fallback para Qwen25VLChatHandler)
        handler = None
        try:
            from llama_cpp.llama_chat_format import MTMDChatHandler
            handler = MTMDChatHandler(clip_model_path=str(self.mmproj_path), verbose=False)
            logger.info("ChatHandler MTMDChatHandler instanciado com sucesso.")
        except Exception as exc_mtmd:
            try:
                from llama_cpp.llama_chat_format import Qwen25VLChatHandler
                handler = Qwen25VLChatHandler(clip_model_path=str(self.mmproj_path), verbose=False)
                logger.info("ChatHandler Qwen25VLChatHandler (fallback) instanciado com sucesso.")
            except Exception as exc_qwen:
                logger.error(f"Falha ao carregar projetor multimodal: {exc_mtmd} | {exc_qwen}")
                raise VLMUnavailableError(
                    f"Falha ao instanciar handler multimodal para {self.mmproj_path}: {exc_mtmd}"
                ) from exc_qwen

        # 6. Configuração de aceleração de GPU
        accel_mode, n_gpu_layers, gpu_ok = self.resolve_effective_acceleration(self.acceleration)
        if n_gpu_layers != 0:
            logger.info(f"Aceleração GPU ativada para VLM (modo={accel_mode}, n_gpu_layers={n_gpu_layers}).")
        else:
            if accel_mode == "gpu" and not gpu_ok:
                logger.warning("Modo GPU selecionado, porém offload de GPU indisponível no ambiente; executando em CPU (n_gpu_layers = 0).")
            else:
                logger.info(f"Executando VLM via CPU (modo={accel_mode}, n_gpu_layers = 0).")

        # 7. Carga da instância Llama
        try:
            from llama_cpp import Llama
            self.chat_handler = handler
            threads = min(8, os.cpu_count() or 4)
            try:
                self.model = Llama(
                    model_path=str(self.model_path),
                    chat_handler=handler,
                    n_ctx=self.n_ctx,
                    n_threads=threads,
                    n_gpu_layers=n_gpu_layers,
                    use_mmap=True,
                    verbose=False,
                )
            except Exception as gpu_err:
                if n_gpu_layers != 0:
                    logger.warning(
                        f"Falha ao inicializar VLM com GPU (n_gpu_layers={n_gpu_layers}): {gpu_err}. "
                        "Realizando fallback automático para CPU (n_gpu_layers=0)."
                    )
                    self.model = Llama(
                        model_path=str(self.model_path),
                        chat_handler=handler,
                        n_ctx=self.n_ctx,
                        n_threads=threads,
                        n_gpu_layers=0,
                        use_mmap=True,
                        verbose=False,
                    )
                else:
                    raise

            # Compatibilidade transparente para chamadas diretas a model.create_chat_completion com thinking_mode
            orig_chat_completion = self.model.create_chat_completion
            def _compat_create_chat_completion(*args, **call_kwargs):
                thinking = call_kwargs.pop("thinking_mode", None)
                if thinking is not None:
                    call_kwargs.setdefault("enable_thinking", bool(thinking))
                    if thinking and call_kwargs.get("temperature", 0.0) == 0.0:
                        call_kwargs["temperature"] = 0.6
                enable_th = call_kwargs.get("enable_thinking")
                if enable_th is not None and self.chat_handler is not None:
                    handler_kwargs = dict(call_kwargs)
                    if args and "messages" not in handler_kwargs:
                        handler_kwargs["messages"] = args[0]
                    try:
                        return self.chat_handler(
                            llama=self.model,
                            **handler_kwargs,
                        )
                    except TypeError:
                        pass
                call_kwargs.pop("enable_thinking", None)
                return orig_chat_completion(*args, **call_kwargs)

            self.model.create_chat_completion = _compat_create_chat_completion
        except Exception as err:
            self.close()
            raise VLMUnavailableError(f"Erro ao instanciar Llama: {err}") from err

        # 8. Cálculo de consumo RSS alocado e reserva realista (cobrindo mmap tardio + KV cache)
        rss_after = MemoryGovernor.get_current_rss_mb()
        delta_mb = max(0.0, rss_after - rss_before)
        files_mb = 0.0
        try:
            total_bytes = self.model_path.stat().st_size + self.mmproj_path.stat().st_size
            if total_bytes > 10 * 1024 * 1024:
                files_mb = total_bytes / (1024.0 * 1024.0)
        except Exception:
            files_mb = 0.0
        reserved_mb = round(max(delta_mb, files_mb), 1)
        self._reserved_mb = reserved_mb
        MemoryGovernor.reserve_model_mb(reserved_mb)
        logger.info(f"Sessão VLM pronta para inferência. RAM reservada: {reserved_mb:.1f} MB.")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Encerra a sessão e descarrega tensores incondicionalmente."""
        self.close()

    def close(self) -> None:
        """Libera tensores de memória C e cancela a reserva no MemoryGovernor."""
        if self.model is not None:
            logger.info("Encerrando sessão VLM e liberando memória...")
            self.model = None
        self.chat_handler = None
        MemoryGovernor.release_model()
        self._reserved_mb = 0.0
        gc.collect()

    def create_chat_completion(
        self,
        messages: List[Dict[str, Any]],
        max_tokens: int = 512,
        temperature: float = 0.0,
        thinking_mode: bool = False,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Executa inferência compatível com chat_handler e create_chat_completion.
        Configura enable_thinking e temperature=0.6 quando thinking_mode for solicitado.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        if thinking_mode:
            if temperature == 0.0:
                temperature = 0.6
            kwargs["enable_thinking"] = True
            kwargs["thinking_mode"] = True
        else:
            kwargs.setdefault("enable_thinking", False)
            kwargs.setdefault("thinking_mode", False)

        if self.chat_handler is not None:
            try:
                return self.chat_handler(
                    llama=self.model,
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    **kwargs,
                )
            except TypeError:
                try:
                    return self.chat_handler(
                        llama=self.model,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                except Exception:
                    pass

        try:
            return self.model.create_chat_completion(
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                **kwargs,
            )
        except TypeError:
            return self.model.create_chat_completion(
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )

    def locate_regions(self, image_rgb: Any) -> List[VlmRegion]:
        """
        Localiza caixas delimitadoras e classifica regiões de interesse na imagem da página inteira.
        Solicita saída JSON com coordenadas normalizadas [0, 1000] e converte para pixels originais.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        data_uri, orig_w, orig_h = encode_image_to_data_uri(image_rgb, max_megapixels=1.0)

        system_prompt = (
            "You are a visual document layout detector for public audit files. "
            "Locate ONLY handwritten notes, stamps, and signatures on this page. "
            "Identify up to 10 main regions. "
            "Respond strictly with a JSON array in the format: "
            '[{"bbox_2d": [x1, y1, x2, y2], "label": "handwriting|stamp|signature"}] '
            "where x1, y1, x2, y2 are normalized coordinates from 0 to 1000. Do not include any explanatory text."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ]

        response = self.create_chat_completion(
            messages=messages,
            max_tokens=256,
            temperature=0.0,
            thinking_mode=False,
        )
        content = response["choices"][0]["message"].get("content", "")
        cleaned = strip_thinking_content(content, thinking_mode=False)
        return parse_vlm_regions_json(cleaned, orig_w, orig_h)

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
        Transcreve com alta precisão o texto visível em um recorte de imagem.
        Utiliza instruções em inglês com regra explícita de preservação do idioma do documento.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        data_uri, _, _ = encode_image_to_data_uri(crop_rgb, max_megapixels=0.6)
        lang_name, illegible_marker = get_document_language_spec(lang)

        system_parts = [
            "You are a specialist document OCR engine for public audit records.",
            (
                f"Language rule: The document is written in {lang_name}. "
                f"Transcribe verbatim in {lang_name}, preserving original spelling, accents, "
                "numbers, currency values, and line breaks. Do NOT translate any text."
            ),
        ]
        if label in ("manuscrito", "handwriting"):
            system_parts.append(
                "Transcribe with extreme accuracy the handwritten cursive or block text visible in this crop "
                "(administrative dispatches, marginal notes, dates, or values), keeping all legible words and original line breaks."
            )
        elif label in ("assinatura", "signature"):
            system_parts.append(
                "Transcribe any legible name, identified rubric, or handwritten text associated with this signature, preserving line breaks."
            )
        else:
            system_parts.append(
                f"Transcribe the exact visible text in this document region ({label}), "
                "faithfully preserving numbers, values, punctuation, and line breaks."
            )

        system_parts.append(
            "Do NOT emit HTML tags (such as <table>, <tr>, <td>, <br>, <figure>, <img>) or Markdown code blocks. "
            "Return ONLY the raw transcribed text."
        )
        system_parts.append(
            f"If a word is completely illegible, write {illegible_marker}. Do not add comments, greetings, or explanations."
        )

        # Suprime tesseract_hint quando label in ("manuscrito", "assinatura") para evitar ancoragem em ruído do OCR
        if tesseract_hint and tesseract_hint.strip() and label not in ("manuscrito", "assinatura", "handwriting", "signature"):
            system_parts.append(
                f"Preliminary optical OCR draft (may contain character errors; fix only what differs from the image):\n{tesseract_hint.strip()}"
            )
        if rules_prompt and rules_prompt.strip():
            system_parts.append(rules_prompt.strip())

        full_system_prompt = "\n\n".join(system_parts)

        # Cálculo de janela de resposta proporcional ao tamanho do rascunho e dimensões do recorte
        crop_pixels = 0
        if hasattr(crop_rgb, "shape") and len(crop_rgb.shape) >= 2:
            crop_pixels = int(crop_rgb.shape[0]) * int(crop_rgb.shape[1])
        elif hasattr(crop_rgb, "size"):
            crop_pixels = int(crop_rgb.size[0]) * int(crop_rgb.size[1])

        tokens_hint = len(tesseract_hint.split()) * 3 if tesseract_hint else 128

        if label == "manuscrito" or crop_pixels > 150_000:
            base_tokens = 768
        elif thinking_mode:
            base_tokens = 512
        else:
            base_tokens = 256

        if thinking_mode:
            max_tokens = max(base_tokens, min(2048, tokens_hint + 512))
            temp = 0.6
        else:
            max_tokens = max(base_tokens, min(1024, max(tokens_hint * 2, base_tokens)))
            temp = 0.0

        messages = [
            {"role": "system", "content": full_system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ]

        response = self.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temp,
            thinking_mode=thinking_mode,
        )
        content = response["choices"][0]["message"].get("content", "")
        cleaned = strip_thinking_content(content, thinking_mode=thinking_mode)
        # Se thinking_mode truncou dentro de <think> retornando vazio, tenta uma vez sem thinking
        if thinking_mode and not cleaned:
            logger.info("Transcrição em thinking_mode truncou antes de </think>; repetindo com thinking_mode=False.")
            retry_max_tokens = max(base_tokens, min(1024, max(tokens_hint * 2, base_tokens)))
            retry_resp = self.create_chat_completion(
                messages=messages,
                max_tokens=retry_max_tokens,
                temperature=0.0,
                thinking_mode=False,
            )
            retry_content = retry_resp["choices"][0]["message"].get("content", "")
            cleaned = strip_thinking_content(retry_content, thinking_mode=False)
        sanitized = strip_forbidden_crop_tags(strip_markdown_fences(cleaned))
        return sanitized.strip()


# ==============================================================================
# Fachada LocalAIEngine (Compatibilidade Retroativa e Transcrição em Massa)
# ==============================================================================


class LocalAIEngine:
    """Inferência multimodal local com descarregamento imediato de memória."""

    _model_instance = None
    _current_model_path: Optional[str] = None
    _session_instance: Optional[VLMSession] = None

    @classmethod
    def is_model_available(cls, model_path: Optional[Union[str, Path]] = None) -> bool:
        """Verifica se o arquivo de pesos quantizados GGUF existe localmente."""
        m_path = resolve_model_path(model_path)
        return m_path.is_file()

    @classmethod
    def load_model(
        cls,
        model_path: Optional[Union[str, Path]] = None,
        acceleration: Optional[str] = None,
    ) -> Any:
        """Carrega o modelo GGUF sob demanda mantendo compatibilidade retroativa."""
        m_path = resolve_model_path(model_path)
        if not cls.is_model_available(m_path):
            raise FileNotFoundError(
                f"Pesos do modelo VLM não encontrados em {m_path}. Por favor, disponibilize o arquivo GGUF."
            )

        if cls._session_instance is not None and cls._current_model_path == str(m_path):
            if acceleration is None or cls._session_instance.acceleration == str(acceleration).strip().lower():
                return cls._session_instance.model

        cls.unload_model()
        session = VLMSession(model_path=m_path, acceleration=acceleration, require_available_ram=False)
        session.__enter__()
        cls._session_instance = session
        cls._model_instance = session.model
        cls._current_model_path = str(m_path)
        return cls._model_instance

    @classmethod
    def unload_model(cls) -> None:
        """Libera os ponteiros C da memória e força coleta de lixo (Retorna RAM a < 400 MB)."""
        if cls._session_instance is not None:
            logger.info("Descarregando modelo VLM via VLMSession e liberando tensores...")
            cls._session_instance.close()
            cls._session_instance = None
        cls._model_instance = None
        cls._current_model_path = None
        MemoryGovernor.release_model()
        gc.collect()
        new_ram = MemoryGovernor.get_current_rss_mb()
        logger.info(f"Memória após descarregamento do VLM: {new_ram} MB")

    @classmethod
    def transcribe_with_rules(
        cls,
        image_bytes: bytes,
        custom_prompt: str = "",
        model_path: Optional[Union[str, Path]] = None,
        thinking_mode: bool = False,
        lang: str = "por",
        acceleration: Optional[str] = None,
    ) -> str:
        """
        Executa transcrição semântica aplicando as diretrizes institucionais do repositório.
        Envia imagem real via Data URI base64 e garante liberação de memória em bloco finally.
        """
        lang_name, _ = get_document_language_spec(lang)
        active_rules = get_active_prompt_rules()
        system_instructions = "\n".join(
            [f"- {r.get('title', '')}: {r.get('system_prompt', '')}" for r in active_rules]
        )
        user_content = custom_prompt or f"Transcribe the full content of this document page with maximum accuracy in {lang_name}."

        full_system_prompt = (
            "You are a specialist public audit document transcription assistant.\n"
            f"Language rule: The document language is {lang_name}. Transcribe all text verbatim in {lang_name} without translating headings, terms, stamps, or notes.\n"
            "Follow these official transcription guidelines strictly:\n"
            f"{system_instructions}\n\n"
            "Formatting rule: Do NOT emit <figure> or <img> tags. Transcribe textual content and tables directly in clean Markdown.\n\n"
            f"Task instruction: {user_content}"
        )

        if not model_path:
            from src.config.settings import settings
            model_path = getattr(settings, "selected_model_path", "") or None
        m_path = resolve_model_path(model_path)
        mmproj_path = resolve_mmproj_path(m_path) if str(m_path) not in ("", ".") else Path("")

        # Se o binário do modelo ou do projetor não estiverem presentes
        if (
            str(m_path) in ("", ".")
            or not m_path.is_file()
            or str(mmproj_path) in ("", ".")
            or not Path(mmproj_path).is_file()
        ):
            target_hint = "pasta `models/`" if str(m_path) in ("", ".") else f"`{m_path}` e `{mmproj_path}`"
            return (
                f"### Transcrição Assistida por IA (Diretrizes CGM-Rio)\n\n"
                f"> [!NOTE]\n"
                f"> O motor de IA Local está pronto. Para habilitar a inferência completa em estações de trabalho, "
                f"insira os arquivos quantizados do modelo (.gguf + mmproj) na {target_hint}.\n\n"
                f"**Diretrizes Institucionais Aplicadas no Pipeline:**\n"
                + "\n".join([f"- **{r.get('code', 'REG')}**: {r.get('title', '')}" for r in active_rules])
                + f"\n\n**Instrução do Auditor:** {user_content}"
            )

        try:
            with VLMSession(
                model_path=m_path,
                mmproj_path=mmproj_path,
                acceleration=acceleration,
                require_available_ram=True,
            ) as session:
                data_uri, _, _ = encode_image_to_data_uri(image_bytes, max_megapixels=1.0)
                messages = [
                    {"role": "system", "content": full_system_prompt},
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": data_uri}},
                        ],
                    },
                ]
                temp = 0.6 if thinking_mode else 0.1
                max_tokens = 2048 if thinking_mode else 1024
                response = session.create_chat_completion(
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temp,
                    thinking_mode=thinking_mode,
                )
                output_text = response["choices"][0]["message"].get("content", "")
                cleaned = strip_thinking_content(output_text, thinking_mode=thinking_mode)
                sanitized = strip_forbidden_doc_tags(strip_markdown_fences(cleaned))
                return sanitized.strip()
        except VLMUnavailableError as exc_vlm:
            logger.warning(f"Inferência VLM cancelada por indisponibilidade de recursos: {exc_vlm}")
            return (
                f"### Transcrição Assistida por IA (Diretrizes CGM-Rio)\n\n"
                f"> [!WARNING]\n"
                f"> Inferência VLM indisponível: {exc_vlm}\n\n"
                f"**Diretrizes Institucionais Aplicadas no Pipeline:**\n"
                + "\n".join([f"- **{r.get('code', 'REG')}**: {r.get('title', '')}" for r in active_rules])
                + f"\n\n**Instrução do Auditor:** {user_content}"
            )
        finally:
            cls.unload_model()

    @classmethod
    def transcribe_document(
        cls,
        input_path: Union[str, Path],
        output_md_path: Optional[Union[str, Path]] = None,
        custom_prompt: str = "",
        pages: Optional[List[int]] = None,
        worker: Any = None,
        model_path: Optional[Union[str, Path]] = None,
        mmproj_path: Optional[Union[str, Path]] = None,
        thinking_mode: bool = False,
        lang: str = "por",
        acceleration: Optional[str] = None,
    ) -> str:
        """
        Transcreve um documento completo mantendo uma única VLMSession aberta durante todo o job.
        Suporta controle cooperativo via worker (is_cancelled, check_pause, emit_progress).
        Salva o resultado consolidado em Markdown caso output_md_path seja fornecido.
        """
        input_file = Path(input_path)
        if not input_file.is_file():
            raise FileNotFoundError(f"Arquivo de documento não encontrado: {input_path}")

        lang_name, _ = get_document_language_spec(lang)
        active_rules = get_active_prompt_rules()
        system_instructions = "\n".join(
            [f"- {r.get('title', '')}: {r.get('system_prompt', '')}" for r in active_rules]
        )
        user_content = custom_prompt or f"Transcribe the full content of this document page with maximum accuracy in {lang_name}."

        full_system_prompt = (
            "You are a specialist public audit document transcription assistant.\n"
            f"Language rule: The document language is {lang_name}. Transcribe all text verbatim in {lang_name} without translating headings, terms, stamps, or notes.\n"
            "Faithfully transcribe numbers, dates, stamps, and signatures following these official guidelines:\n"
            f"{system_instructions}\n\n"
            "Formatting rule: Do NOT emit <figure> or <img> tags. Transcribe textual content and tables directly in clean Markdown.\n\n"
            f"Task instruction: {user_content}"
        )

        from src.engines.pdf_structural import PDFStructuralEngine

        doc = PDFStructuralEngine.open_document_as_pdf(str(input_file))
        total_pages = len(doc)

        # Seleciona páginas alvo (1-indexed)
        if pages:
            target_pages = [p for p in pages if 1 <= p <= total_pages]
        else:
            target_pages = list(range(1, total_pages + 1))

        transcribed_sections: List[str] = []

        try:
            with VLMSession(
                model_path=model_path,
                mmproj_path=mmproj_path,
                acceleration=acceleration,
                require_available_ram=True,
            ) as session:
                for idx, page_num in enumerate(target_pages):
                    # Verificação de interrupção ou pausa solicitada pelo usuário
                    if worker is not None:
                        if getattr(worker, "is_cancelled", False):
                            logger.info("Processamento de documento interrompido pelo usuário.")
                            break
                        check_pause = getattr(worker, "check_pause", None)
                        if callable(check_pause):
                            check_pause()
                        emit_progress = getattr(worker, "emit_progress", None)
                        if callable(emit_progress):
                            emit_progress(
                                idx + 1,
                                len(target_pages),
                                f"Transcrevendo página {page_num}/{total_pages} com VLM local...",
                            )

                    # Renderização da página em 150 DPI para transcrição semântica
                    page = doc.load_page(page_num - 1)
                    pix = page.get_pixmap(dpi=150)
                    page_png_bytes = pix.tobytes("png")

                    data_uri, _, _ = encode_image_to_data_uri(page_png_bytes, max_megapixels=1.0)
                    messages = [
                        {"role": "system", "content": full_system_prompt},
                        {
                            "role": "user",
                            "content": [
                                {"type": "image_url", "image_url": {"url": data_uri}},
                            ],
                        },
                    ]

                    temp = 0.6 if thinking_mode else 0.0
                    max_tokens = 2048 if thinking_mode else 1536

                    response = session.create_chat_completion(
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temp,
                        thinking_mode=thinking_mode,
                    )
                    page_raw = response["choices"][0]["message"].get("content", "")
                    cleaned = strip_thinking_content(page_raw, thinking_mode=thinking_mode)
                    page_text = strip_forbidden_doc_tags(strip_markdown_fences(cleaned)).strip()
                    transcribed_sections.append(f"## Página {page_num}\n\n{page_text}")
                    if (idx + 1) % BATCH_SIZE == 0:
                        MemoryGovernor.enforce_clean_cycle()
        except VLMUnavailableError as exc_vlm:
            logger.warning(
                f"Transcrição do documento cancelada por indisponibilidade de recursos VLM: {exc_vlm}"
            )
            transcribed_sections.append(
                f"> [!WARNING]\n> Inferência VLM indisponível: {exc_vlm}"
            )
        finally:
            doc.close()
            MemoryGovernor.enforce_clean_cycle()

        final_markdown = "\n\n---\n\n".join(transcribed_sections)

        if output_md_path:
            out_p = Path(output_md_path)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(final_markdown, encoding="utf-8")
            logger.info(f"Transcrição de documento consolidada salva em: {output_md_path}")

        return final_markdown
