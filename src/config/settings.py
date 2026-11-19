"""
Gerenciamento de configurações e preferências do usuário com persistência JSON.
AuditPDF - CGM-Rio.
"""
import json
import logging
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field

from src.config.constants import (
    SETTINGS_PATH,
    get_available_vlm_models,
    get_model_display_name,
    resolve_model_path,
)

logger = logging.getLogger("AuditPDF.Settings")

class UserSettings(BaseModel):
    # Geral
    theme: str = Field(default="light", description="Tema visual: light ou dark")
    workspace_dir: str = Field(default="", description="Diretório de trabalho padrão do auditor")
    recent_files: List[str] = Field(default_factory=list, description="Lista de arquivos abertos recentemente")
    max_recent_files: int = Field(default=10, description="Quantidade máxima de arquivos no histórico")
    
    # OCR e PDF/A
    ocr_mode: str = Field(default="hybrid", description="Modo de OCR: fast, hybrid ou accurate")
    ocr_language: str = Field(default="por", description="Idioma padrão do Tesseract: por, eng, etc.")
    pdfa_conformance: str = Field(default="PDF/A-2b", description="Perfil de preservação digital")
    auto_deskew_default: bool = Field(default=True, description="Habilitar correção de inclinação por padrão")
    remove_blank_pages_default: bool = Field(default=False, description="Descartar páginas em branco automaticamente")
    
    # Tabelas e Excel
    excel_auto_sum: bool = Field(default=True, description="Inserir linha de total =SOMA() em tabelas contábeis")
    excel_open_after_export: bool = Field(default=False, description="Abrir o Excel automaticamente após exportar")
    
    # IA Local e VLM
    selected_model_path: str = Field(default="", description="Caminho do modelo GGUF")
    vlm_acceleration: str = Field(default="auto", description="Aceleração de hardware VLM: auto, cpu ou gpu")
    vlm_model_variant: str = Field(default="", description="Nome/variante do modelo VLM local")
    vlm_ctx_size: int = Field(default=8192, description="Janela de contexto do VLM local em tokens")
    thinking_mode_default: bool = Field(default=True, description="Thinking Mode ativo por padrão na IA")
    tesseract_cmd_path: str = Field(default="", description="Caminho customizado do executável Tesseract")
    output_destination_mode: str = Field(default="same_folder", description="'same_folder' ou 'custom_folder'")
    custom_output_dir: str = Field(default="", description="Pasta de saída unificada quando custom_folder")
    active_prompt_rules: List[str] = Field(
        default_factory=lambda: ["KEEP_LAYOUT", "STRIP_HEADERS", "TRANSCRIBE_HAND", "STANDARDIZE_CURR"],
        description="Códigos das regras institucionais ativas"
    )

    # IA Externa e Provedores de API
    ai_engine_type: str = Field(default="local", description="Motor de IA padrão: 'local' ou 'api'")
    api_provider_type: str = Field(default="gemini", description="Tipo de provedor: 'gemini', 'openai', 'anthropic', 'ollama', 'custom'")
    api_base_url: str = Field(default="https://generativelanguage.googleapis.com", description="URL Base da API externa")
    api_model_name: str = Field(default="gemini-2.5-flash", description="Modelo da API externa (ex: gemini-2.5-flash, gpt-4o-mini, claude-3-5-sonnet-20241022)")
    api_detected_models: List[str] = Field(default_factory=list, description="Modelos detectados automaticamente para o provedor externo")
    api_timeout_seconds: int = Field(default=60, description="Timeout em segundos para requisições de API")
    strict_offline_lock: bool = Field(default=True, description="Travar modo 100% Offline (oculta e desativa qualquer saída para a nuvem)")

    def add_recent_file(self, file_path: str) -> None:
        p = str(Path(file_path).resolve())
        if p in self.recent_files:
            self.recent_files.remove(p)
        self.recent_files.insert(0, p)
        if len(self.recent_files) > self.max_recent_files:
            self.recent_files = self.recent_files[:self.max_recent_files]
        self.save()

    def remove_recent_file(self, file_path: str) -> None:
        try:
            resolved = str(Path(file_path).resolve())
        except Exception:
            resolved = str(file_path)
        self.recent_files = [
            f for f in self.recent_files
            if f != file_path and f != resolved and str(Path(f).resolve()) != resolved
        ]
        self.save()

    def save(self) -> None:
        try:
            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                f.write(self.model_dump_json(indent=2))
        except Exception as e:
            logger.error(f"Erro ao salvar configurações do usuário: {e}")

    @classmethod
    def load(cls) -> "UserSettings":
        if SETTINGS_PATH.exists():
            try:
                with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                instance = cls(**data)
                migrated = False
                discovered_models = get_available_vlm_models()
                resolved_current = (
                    resolve_model_path(instance.selected_model_path)
                    if instance.selected_model_path
                    else Path("")
                )
                if (
                    not instance.selected_model_path
                    or str(resolved_current) in ("", ".")
                    or not resolved_current.is_file()
                ):
                    if discovered_models:
                        instance.selected_model_path = discovered_models[0][1]
                        instance.vlm_model_variant = get_model_display_name(instance.selected_model_path)
                        migrated = True
                    elif instance.selected_model_path:
                        instance.selected_model_path = ""
                        instance.vlm_model_variant = ""
                        migrated = True
                else:
                    expected_variant = get_model_display_name(instance.selected_model_path)
                    if instance.vlm_model_variant != expected_variant:
                        instance.vlm_model_variant = expected_variant
                        migrated = True

                # Normaliza identificadores de modelo de API externa (ex: 'Gemini' -> 'gemini-2.5-flash')
                try:
                    from src.engines.providers.api_provider import normalize_model_name
                    if (instance.api_model_name or "").strip().lower() != "auto":
                        norm_model = normalize_model_name(instance.api_provider_type, instance.api_model_name)
                        if norm_model != instance.api_model_name:
                            instance.api_model_name = norm_model
                            migrated = True
                except Exception:
                    pass

                accel_norm = (getattr(instance, "vlm_acceleration", "auto") or "auto").strip().lower()
                if accel_norm not in ("auto", "cpu", "gpu"):
                    accel_norm = "auto"
                if accel_norm != instance.vlm_acceleration:
                    instance.vlm_acceleration = accel_norm
                    migrated = True

                # Garante inicialização sempre travada em modo local (exige ativação explícita nas configurações)
                if not instance.strict_offline_lock or instance.ai_engine_type != "local":
                    instance.strict_offline_lock = True
                    instance.ai_engine_type = "local"
                    migrated = True

                if migrated:
                    instance.save()
                return instance
            except Exception as e:
                logger.warning(f"Falha ao ler {SETTINGS_PATH}, recriando padrões: {e}")
        instance = cls()
        discovered_models = get_available_vlm_models()
        if discovered_models:
            instance.selected_model_path = discovered_models[0][1]
            instance.vlm_model_variant = get_model_display_name(instance.selected_model_path)
        instance.save()
        return instance

# Singleton global de configurações
settings = UserSettings.load()
