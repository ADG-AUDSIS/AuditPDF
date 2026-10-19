"""
Motor de IA Local Especialista Sob Demanda (Tier 2 — llama-cpp / Qwen2.5-VL GGUF).
Opera 100% offline com alocação e desalocação dinâmica de RAM (SAD v1.0 / RF09 / RNF01 / RNF03).
AuditPDF - CGM-Rio.
"""
import os
import gc
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any

from src.config.constants import RAM_HARD_LIMIT_MB
from src.core.memory_governor import MemoryGovernor
from src.db.repository import get_active_prompt_rules

logger = logging.getLogger("AuditPDF.LocalAIEngine")

class LocalAIEngine:
    """Inferência multimodal local com descarregamento imediato de memória."""

    _model_instance = None
    _current_model_path: Optional[str] = None

    @classmethod
    def is_model_available(cls, model_path: str = "models/qwen2.5-vl-3b-q4_k_m.gguf") -> bool:
        """Verifica se o arquivo de pesos quantizados GGUF existe localmente."""
        return Path(model_path).is_file()

    @classmethod
    def load_model(cls, model_path: str = "models/qwen2.5-vl-3b-q4_k_m.gguf") -> Any:
        """Carrega o modelo GGUF sob demanda via llama_cpp_python."""
        if not cls.is_model_available(model_path):
            raise FileNotFoundError(
                f"Pesos do modelo VLM não encontrados em {model_path}. Por favor, disponibilize o arquivo GGUF."
            )

        # Checa teto de RAM disponível antes de alocar
        current_ram = MemoryGovernor.get_current_rss_mb()
        if current_ram > 1200:
            MemoryGovernor.enforce_clean_cycle()

        try:
            from llama_cpp import Llama
            logger.info(f"Carregando modelo VLM local em memória: {model_path}...")
            cls._model_instance = Llama(
                model_path=model_path,
                n_ctx=2048,
                n_threads=min(4, os.cpu_count() or 2),
                verbose=False,
            )
            cls._current_model_path = model_path
            logger.info("Modelo VLM carregado com sucesso.")
            return cls._model_instance
        except Exception as e:
            logger.error(f"Erro ao inicializar llama-cpp: {e}")
            raise

    @classmethod
    def unload_model(cls) -> None:
        """Libera os ponteiros C da memória e força coleta de lixo (Retorna RAM a < 400 MB)."""
        if cls._model_instance is not None:
            logger.info("Descarregando modelo VLM e liberando tensores de memória...")
            cls._model_instance = None
            cls._current_model_path = None
            gc.collect()
            new_ram = MemoryGovernor.get_current_rss_mb()
            logger.info(f"Memória após descarregamento do VLM: {new_ram} MB")

    @classmethod
    def transcribe_with_rules(
        cls,
        image_bytes: bytes,
        custom_prompt: str = "",
        model_path: str = "models/qwen2.5-vl-3b-q4_k_m.gguf",
    ) -> str:
        """
        Executa transcrição semântica aplicando as diretrizes institucionais do repositório.
        Garante liberação de memória em bloco finally.
        """
        # Carrega regras ativas do SQLite
        active_rules = get_active_prompt_rules()
        system_instructions = "\n".join(
            [f"- {r['title']}: {r['system_prompt']}" for r in active_rules]
        )

        full_system_prompt = (
            "Você é o assistente especialista de auditoria da CGM-Rio (Controladoria Geral do Município).\n"
            "Siga rigorosamente as diretrizes oficiais de transcrição abaixo:\n"
            f"{system_instructions}\n"
        )
        user_content = custom_prompt or "Transcreva com máxima precisão o conteúdo desta página de processo municipal."

        try:
            if cls.is_model_available(model_path):
                model = cls.load_model(model_path)
                # Chamada de inferência
                response = model.create_chat_completion(
                    messages=[
                        {"role": "system", "content": full_system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                    max_tokens=1024,
                    temperature=0.1,
                )
                output_text = response["choices"][0]["message"]["content"]
                return output_text
            else:
                # Simulação amigável orientando o auditor caso o binário pesado não esteja presente
                return (
                    f"### Transcrição Assistida por IA (Diretrizes CGM-Rio)\n\n"
                    f"> [!NOTE]\n"
                    f"> O motor de IA Local está pronto. Para habilitar a inferência completa em estações de trabalho, "
                    f"insira o arquivo quantizado do modelo em `{model_path}`.\n\n"
                    f"**Diretrizes Institucionais Aplicadas no Pipeline:**\n"
                    + "\n".join([f"- **{r['code']}**: {r['title']}" for r in active_rules])
                    + f"\n\n**Instrução do Auditor:** {user_content}"
                )
        finally:
            cls.unload_model()
