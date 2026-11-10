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
    RAM_HARD_LIMIT_MB,
    VLM_MODEL_PATH,
    VLM_MMPROJ_PATH,
    VLM_MIN_FREE_RAM_MB,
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
        acceleration: str = "auto",
        n_ctx: int = VLM_CTX,
        min_free_ram_mb: float = VLM_MIN_FREE_RAM_MB,
        require_available_ram: bool = True,
    ):
        self.model_path = resolve_model_path(model_path)
        self.mmproj_path = Path(mmproj_path) if mmproj_path else resolve_mmproj_path(self.model_path)
        self.acceleration = acceleration
        self.n_ctx = n_ctx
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
            if hasattr(llama_cpp, "llama_supports_gpu_offload"):
                return bool(llama_cpp.llama_supports_gpu_offload())
            return False
        except Exception:
            return False

    @classmethod
    def check_availability(
        cls,
        model_path: Optional[Union[str, Path]] = None,
        mmproj_path: Optional[Union[str, Path]] = None,
        min_free_ram_mb: float = VLM_MIN_FREE_RAM_MB,
    ) -> Dict[str, Any]:
        """
        Verifica a prontidão da estação de trabalho para execução do motor VLM local.
        Retorna dicionário estruturado para consumo pela interface gráfica e pelo orquestrador.
        """
        m_path = resolve_model_path(model_path)
        p_path = Path(mmproj_path) if mmproj_path else resolve_mmproj_path(m_path)
        model_exists = m_path.is_file()
        mmproj_exists = p_path.is_file()
        free_ram_mb = MemoryGovernor.get_available_system_ram_mb()
        gpu_supported = cls.detect_gpu_support()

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
                "gpu_supported": gpu_supported,
                "reason": "Biblioteca llama_cpp não está instalada no ambiente.",
            }

        if not model_exists or not mmproj_exists:
            missing = []
            if not model_exists:
                missing.append(f"modelo ({m_path.name})")
            if not mmproj_exists:
                missing.append(f"projetor visual ({p_path.name})")
            return {
                "available": False,
                "model_exists": model_exists,
                "mmproj_exists": mmproj_exists,
                "free_ram_mb": free_ram_mb,
                "gpu_supported": gpu_supported,
                "reason": f"Arquivos GGUF ausentes: {', '.join(missing)}.",
            }

        if free_ram_mb < min_free_ram_mb:
            return {
                "available": False,
                "model_exists": model_exists,
                "mmproj_exists": mmproj_exists,
                "free_ram_mb": free_ram_mb,
                "gpu_supported": gpu_supported,
                "reason": f"Memória RAM livre insuficiente ({free_ram_mb:.0f} MB < {min_free_ram_mb:.0f} MB).",
            }

        return {
            "available": True,
            "model_exists": model_exists,
            "mmproj_exists": mmproj_exists,
            "free_ram_mb": free_ram_mb,
            "gpu_supported": gpu_supported,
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
        if not self.model_path.is_file() or not self.mmproj_path.is_file():
            raise VLMUnavailableError(
                f"Pesos do modelo VLM ({self.model_path}) ou projetor multimodal ({self.mmproj_path}) não encontrados."
            )

        # 3. Validação de teto de RAM livre no sistema
        free_ram = MemoryGovernor.get_available_system_ram_mb()
        if self.require_available_ram and free_ram < self.min_free_ram_mb:
            raise VLMUnavailableError(
                f"Memória RAM livre insuficiente ({free_ram:.0f} MB < {self.min_free_ram_mb:.0f} MB)."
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
        gpu_ok = self.detect_gpu_support()
        if self.acceleration == "gpu" or (self.acceleration == "auto" and gpu_ok):
            n_gpu_layers = -1
            logger.info("Aceleração GPU ativada para VLM (n_gpu_layers = -1).")
        else:
            n_gpu_layers = 0
            logger.info("Executando VLM via CPU (n_gpu_layers = 0).")

        # 7. Carga da instância Llama
        try:
            from llama_cpp import Llama
            self.chat_handler = handler
            threads = min(8, os.cpu_count() or 4)
            self.model = Llama(
                model_path=str(self.model_path),
                chat_handler=handler,
                n_ctx=self.n_ctx,
                n_threads=threads,
                n_gpu_layers=n_gpu_layers,
                use_mmap=True,
                verbose=False,
            )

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

        # 8. Cálculo de consumo RSS alocado e registro no MemoryGovernor
        rss_after = MemoryGovernor.get_current_rss_mb()
        delta_mb = max(0.0, rss_after - rss_before)
        self._reserved_mb = delta_mb
        MemoryGovernor.reserve_model_mb(delta_mb)
        logger.info(f"Sessão VLM pronta para inferência. RAM reservada: {delta_mb:.1f} MB.")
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

        data_uri, orig_w, orig_h = encode_image_to_data_uri(image_rgb, max_megapixels=0.5)

        system_prompt = (
            "Você é um detector visual de documentos de processos públicos da CGM-Rio. "
            "Localize exclusivamente anotações manuscritas, carimbos e assinaturas nesta página. "
            "Identifique até 5 macro-regiões principais. "
            "Responda estritamente com um JSON no formato: "
            '[{"bbox_2d": [x1, y1, x2, y2], "label": "manuscrito|carimbo|assinatura"}] '
            "onde x1, y1, x2, y2 estão na escala normalizada de 0 a 1000. Não inclua texto explicativo."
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
    ) -> str:
        """
        Transcreve com alta precisão o texto visível em um recorte de imagem.
        Aplica diretrizes da auditoria e aproveita rascunho do Tesseract como âncora contextual.
        """
        if self.model is None:
            raise VLMUnavailableError("Sessão VLM não está inicializada.")

        data_uri, _, _ = encode_image_to_data_uri(crop_rgb, max_megapixels=0.6)

        system_parts = [
            "Você é um motor de OCR especialista da CGM-Rio.",
        ]
        if label == "manuscrito":
            system_parts.append(
                "Transcreva com extrema atenção e fidelidade o texto manuscrito em caligrafia "
                "administrativa visível neste recorte (despachos, notas, observações, valores ou datas cursivas). "
                "Decifre a caligrafia cursiva ou de forma mantendo todas as palavras legíveis e quebras de linha originais."
            )
        elif label == "assinatura":
            system_parts.append(
                "Transcreva qualquer nome legível, rubrica identificada ou texto manuscrito "
                "associado a esta assinatura, preservando quebras de linha."
            )
        else:
            system_parts.append(
                f"Transcreva exatamente o texto visível neste recorte documental ({label}), "
                "preservando fielmente números, valores, pontuação e quebras de linha."
            )

        system_parts.append(
            "É expressamente proibido o uso de tags HTML (tais como <table>, <tr>, <td>, <br>, <figure>, <img>) "
            "e blocos Markdown. Retorne exclusivamente o texto transcrito puro."
        )
        system_parts.append(
            "Se uma palavra for totalmente ilegível, escreva [ilegível]. Não adicione comentários, saudações nem explicações."
        )

        # Suprime tesseract_hint quando label in ("manuscrito", "assinatura") para evitar ancoragem em ruído do OCR
        if tesseract_hint and tesseract_hint.strip() and label not in ("manuscrito", "assinatura"):
            system_parts.append(
                f"Rascunho preliminar do OCR óptico (pode conter erros de caracteres; "
                f"corrija apenas o que divergir da imagem):\n{tesseract_hint.strip()}"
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
    def load_model(cls, model_path: Optional[Union[str, Path]] = None) -> Any:
        """Carrega o modelo GGUF sob demanda mantendo compatibilidade retroativa."""
        m_path = resolve_model_path(model_path)
        if not cls.is_model_available(m_path):
            raise FileNotFoundError(
                f"Pesos do modelo VLM não encontrados em {m_path}. Por favor, disponibilize o arquivo GGUF."
            )

        if cls._session_instance is not None and cls._current_model_path == str(m_path):
            return cls._session_instance.model

        cls.unload_model()
        session = VLMSession(model_path=m_path, require_available_ram=False)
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
    ) -> str:
        """
        Executa transcrição semântica aplicando as diretrizes institucionais do repositório.
        Envia imagem real via Data URI base64 e garante liberação de memória em bloco finally.
        """
        active_rules = get_active_prompt_rules()
        system_instructions = "\n".join(
            [f"- {r.get('title', '')}: {r.get('system_prompt', '')}" for r in active_rules]
        )
        user_content = custom_prompt or "Transcreva com máxima precisão o conteúdo desta página de processo municipal."

        full_system_prompt = (
            "Você é o assistente especialista de auditoria da CGM-Rio (Controladoria Geral do Município).\n"
            "Siga rigorosamente as diretrizes oficiais de transcrição abaixo:\n"
            f"{system_instructions}\n\n"
            "Diretriz de formatação: Não emita tags <figure> ou <img>. Transcreva diretamente o conteúdo textual ou tabelas correspondentes em Markdown.\n\n"
            f"Instrução de trabalho: {user_content}"
        )

        m_path = resolve_model_path(model_path)
        mmproj_path = resolve_mmproj_path(m_path)

        # Se o binário do modelo ou do projetor não estiverem presentes
        if not m_path.is_file() or not Path(mmproj_path).is_file():
            return (
                f"### Transcrição Assistida por IA (Diretrizes CGM-Rio)\n\n"
                f"> [!NOTE]\n"
                f"> O motor de IA Local está pronto. Para habilitar a inferência completa em estações de trabalho, "
                f"insira os arquivos quantizados do modelo em `{m_path}` e `{mmproj_path}`.\n\n"
                f"**Diretrizes Institucionais Aplicadas no Pipeline:**\n"
                + "\n".join([f"- **{r.get('code', 'REG')}**: {r.get('title', '')}" for r in active_rules])
                + f"\n\n**Instrução do Auditor:** {user_content}"
            )

        try:
            with VLMSession(model_path=m_path, mmproj_path=mmproj_path, require_available_ram=True) as session:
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
    ) -> str:
        """
        Transcreve um documento completo mantendo uma única VLMSession aberta durante todo o job.
        Suporta controle cooperativo via worker (is_cancelled, check_pause, emit_progress).
        Salva o resultado consolidado em Markdown caso output_md_path seja fornecido.
        """
        input_file = Path(input_path)
        if not input_file.is_file():
            raise FileNotFoundError(f"Arquivo de documento não encontrado: {input_path}")

        active_rules = get_active_prompt_rules()
        system_instructions = "\n".join(
            [f"- {r.get('title', '')}: {r.get('system_prompt', '')}" for r in active_rules]
        )
        user_content = custom_prompt or "Transcreva com máxima precisão o conteúdo desta página de processo municipal."

        full_system_prompt = (
            "Você é o assistente especialista de auditoria da CGM-Rio (Controladoria Geral do Município).\n"
            "Transcreva fielmente o conteúdo do processo, preservando números, datas, carimbos e assinaturas.\n"
            f"{system_instructions}\n\n"
            "Diretriz de formatação: Não emita tags <figure> ou <img>. Transcreva diretamente o conteúdo textual ou tabelas correspondentes em Markdown.\n\n"
            f"Instrução de trabalho: {user_content}"
        )

        import fitz
        doc = fitz.open(str(input_file))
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
        except VLMUnavailableError as exc_vlm:
            logger.warning(
                f"Transcrição do documento cancelada por indisponibilidade de recursos VLM: {exc_vlm}"
            )
            transcribed_sections.append(
                f"> [!WARNING]\n> Inferência VLM indisponível: {exc_vlm}"
            )
        finally:
            doc.close()

        final_markdown = "\n\n---\n\n".join(transcribed_sections)

        if output_md_path:
            out_p = Path(output_md_path)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(final_markdown, encoding="utf-8")
            logger.info(f"Transcrição de documento consolidada salva em: {output_md_path}")

        return final_markdown
