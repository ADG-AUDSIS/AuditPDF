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
Gerenciamento de configurações e preferências do usuário com persistência JSON.
AuditPDF - CGM-Rio.
"""
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, ValidationError

from src.config.constants import (
    BASE_DIR,
    SETTINGS_PATH,
    VLM_DEFAULT_MIN_P,
    VLM_DEFAULT_PRESENCE_PENALTY,
    VLM_DEFAULT_REPEAT_PENALTY,
    VLM_DEFAULT_TEMPERATURE,
    VLM_DEFAULT_TOP_K,
    VLM_DEFAULT_TOP_P,
    VLM_DEFAULT_TYPICAL_P,
    get_available_vlm_models,
    get_model_display_name,
    resolve_model_path,
)
from src.utils.atomic_io import write_text_atomic

logger = logging.getLogger("AuditPDF.Settings")

def _safe_resolve(file_path: str) -> str:
    """Resolve caminho de arquivo sem lançar exceções em UNC ou caminhos inválidos."""
    try:
        return str(Path(file_path).resolve())
    except Exception:
        return str(file_path)


class UserSettings(BaseModel):
    # Geral
    theme: Literal["light", "dark"] = Field(default="light", description="Tema visual: light ou dark")
    workspace_dir: str = Field(default="", description="Diretório de trabalho padrão do auditor")
    recent_files: List[str] = Field(default_factory=list, description="Lista de arquivos abertos recentemente")
    max_recent_files: int = Field(default=10, ge=1, le=100, description="Quantidade máxima de arquivos no histórico")
    
    # OCR e PDF/A
    ocr_mode: Literal["fast", "hybrid", "accurate"] = Field(default="hybrid", description="Modo de OCR: fast, hybrid ou accurate")
    ocr_language: str = Field(default="por", description="Idioma padrão do Tesseract: por, eng, etc.")
    pdfa_conformance: str = Field(default="PDF/A-2b", description="Perfil de preservação digital")
    auto_deskew_default: bool = Field(default=True, description="Habilitar correção de inclinação por padrão")
    remove_blank_pages_default: bool = Field(default=False, description="Descartar páginas em branco automaticamente")
    
    # IA Local e VLM
    selected_model_path: str = Field(default="", description="Caminho do modelo GGUF")
    vlm_acceleration: Literal["auto", "cpu", "gpu"] = Field(default="auto", description="Aceleração de hardware VLM: auto, cpu ou gpu")
    vlm_model_variant: str = Field(default="", description="Nome/variante do modelo VLM local")
    vlm_ctx_size: int = Field(default=8192, ge=512, le=131072, description="Janela de contexto do VLM local em tokens")
    vlm_temperature: float = Field(default=VLM_DEFAULT_TEMPERATURE, ge=0.0, le=2.0, description="Temperatura de amostragem do VLM local")
    vlm_top_p: float = Field(default=VLM_DEFAULT_TOP_P, ge=0.0, le=1.0, description="Nucleus sampling (top_p) do VLM local")
    vlm_top_k: int = Field(default=VLM_DEFAULT_TOP_K, ge=0, le=500, description="Limite top_k de tokens candidatos do VLM local")
    vlm_min_p: float = Field(default=VLM_DEFAULT_MIN_P, ge=0.0, le=1.0, description="Corte proporcional min_p do VLM local")
    vlm_typical_p: float = Field(default=VLM_DEFAULT_TYPICAL_P, ge=0.0, le=1.0, description="Amostragem localmente típica (typical_p)")
    vlm_repeat_penalty: float = Field(default=VLM_DEFAULT_REPEAT_PENALTY, ge=0.5, le=2.0, description="Penalidade de repetição (1.0 = desativada, recomendado p/ OCR)")
    vlm_presence_penalty: float = Field(default=VLM_DEFAULT_PRESENCE_PENALTY, ge=-2.0, le=2.0, description="Penalidade de presença para reduzir loops sem corromper grafia")
    thinking_mode_default: bool = Field(default=True, description="Thinking Mode ativo por padrão na IA")
    tesseract_cmd_path: str = Field(default="", description="Caminho customizado do executável Tesseract")
    output_destination_mode: Literal["same_folder", "custom_folder"] = Field(default="same_folder", description="'same_folder' ou 'custom_folder'")
    custom_output_dir: str = Field(default="", description="Pasta de saída unificada quando custom_folder")

    # IA Externa e Provedores de API
    ai_engine_type: Literal["local", "api"] = Field(default="local", description="Motor de IA padrão: 'local' ou 'api'")
    api_provider_type: Literal["gemini", "openai", "anthropic", "ollama", "custom"] = Field(default="gemini", description="Tipo de provedor: 'gemini', 'openai', 'anthropic', 'ollama', 'custom'")
    api_base_url: str = Field(default="https://generativelanguage.googleapis.com", description="URL Base da API externa")
    api_model_name: str = Field(default="gemini-2.5-flash", description="Modelo da API externa (ex: gemini-2.5-flash, gpt-4o-mini, claude-3-5-sonnet-20241022)")
    api_detected_models: List[str] = Field(default_factory=list, description="Modelos detectados automaticamente para o provedor externo")
    api_timeout_seconds: int = Field(default=60, ge=1, le=600, description="Timeout em segundos para requisições de API")
    strict_offline_lock: bool = Field(default=True, description="Travar modo 100% Offline (oculta e desativa qualquer saída para a nuvem)")

    def add_recent_file(self, file_path: str) -> None:
        p = _safe_resolve(file_path)
        if p in self.recent_files:
            self.recent_files.remove(p)
        self.recent_files.insert(0, p)
        if len(self.recent_files) > self.max_recent_files:
            self.recent_files = self.recent_files[:self.max_recent_files]
        self.save()

    def remove_recent_file(self, file_path: str) -> None:
        resolved = _safe_resolve(file_path)
        self.recent_files = [
            f for f in self.recent_files
            if f != file_path and f != resolved and _safe_resolve(f) != resolved
        ]
        self.save()

    @staticmethod
    def _parse_dotenv_file(env_file: Path, allowed_keys: tuple[str, ...]) -> Dict[str, str]:
        """Analisa um arquivo .env preservando aspas, prefixo 'export' e comentários inline."""
        parsed: Dict[str, str] = {}
        try:
            content = env_file.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            logger.debug(f"Não foi possível ler arquivo .env ({env_file}): {exc}")
            return parsed

        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export ") and "=" in line[7:]:
                line = line[7:].strip()
            if "=" not in line:
                continue

            raw_key, raw_val = line.split("=", 1)
            key = raw_key.strip().upper()
            if key not in allowed_keys:
                continue

            val = raw_val.strip()
            if not val:
                continue
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1].strip()
            else:
                if " #" in val:
                    val = val.split(" #", 1)[0].strip()
                elif "\t#" in val:
                    val = val.split("\t#", 1)[0].strip()
            if val:
                parsed[key] = val
        return parsed

    @staticmethod
    def _read_env_overrides() -> Dict[str, str]:
        """Lê variáveis suportadas do arquivo .env e de os.environ."""
        keys = (
            "TESSERACT_CMD",
            "AUDITPDF_OFFLINE_ONLY",
            "AUDITPDF_API_BASE_URL",
            "AUDITPDF_API_MODEL",
        )
        merged: Dict[str, str] = {}
        env_file = BASE_DIR / ".env"
        if env_file.is_file():
            merged.update(UserSettings._parse_dotenv_file(env_file, keys))
        for k in keys:
            env_val = os.environ.get(k)
            if env_val is not None and env_val.strip():
                merged[k] = env_val.strip()
        return merged

    @classmethod
    def _apply_env_overrides(cls, instance: "UserSettings", loaded_keys: set[str]) -> bool:
        """Aplica variáveis .env/ambiente respeitando preferências persistidas e trava offline."""
        env_vals = cls._read_env_overrides()
        changed = False
        if env_vals.get("TESSERACT_CMD") and not instance.tesseract_cmd_path:
            instance.tesseract_cmd_path = env_vals["TESSERACT_CMD"]
            changed = True
        if env_vals.get("AUDITPDF_API_BASE_URL") and "api_base_url" not in loaded_keys:
            instance.api_base_url = env_vals["AUDITPDF_API_BASE_URL"]
            changed = True
        if env_vals.get("AUDITPDF_API_MODEL") and "api_model_name" not in loaded_keys:
            instance.api_model_name = env_vals["AUDITPDF_API_MODEL"]
            changed = True
        offline_env = env_vals.get("AUDITPDF_OFFLINE_ONLY", "").lower()
        if offline_env in ("true", "1", "yes"):
            if not instance.strict_offline_lock or instance.ai_engine_type != "local":
                instance.strict_offline_lock = True
                instance.ai_engine_type = "local"
                changed = True
        return changed

    def save(self) -> None:
        try:
            write_text_atomic(SETTINGS_PATH, self.model_dump_json(indent=2), encoding="utf-8")
        except Exception as e:
            logger.error(f"Erro ao salvar configurações do usuário: {e}")

    @classmethod
    def load(cls) -> "UserSettings":
        if SETTINGS_PATH.exists():
            try:
                with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError("settings.json não contém um objeto JSON válido")
                migrated = False
                if isinstance(data.get("vlm_acceleration"), str):
                    norm_acc = data["vlm_acceleration"].strip().lower()
                    if norm_acc in ("auto", "cpu", "gpu") and norm_acc != data["vlm_acceleration"]:
                        data["vlm_acceleration"] = norm_acc
                        migrated = True
                try:
                    instance = cls(**data)
                except ValidationError as val_err:
                    logger.warning(f"Campos inválidos em {SETTINGS_PATH}; recuperando valores válidos: {val_err}")
                    defaults = cls().model_dump()
                    recovered: Dict[str, Any] = {}
                    for k, v in data.items():
                        if k not in cls.model_fields:
                            continue
                        try:
                            cls.model_validate({**defaults, k: v})
                            recovered[k] = v
                        except ValidationError:
                            logger.warning(f"Campo '{k}' ignorado por valor inválido: {v!r}")
                    instance = cls(**recovered)
                    migrated = True
                migrated = cls._apply_env_overrides(instance, set(data.keys())) or migrated
                discovered_models = get_available_vlm_models()
                resolved_current = (
                    resolve_model_path(instance.selected_model_path)
                    if instance.selected_model_path
                    else None
                )
                if (
                    not instance.selected_model_path
                    or resolved_current is None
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
                try:
                    backup_path = SETTINGS_PATH.with_name(f"{SETTINGS_PATH.name}.bak")
                    shutil.copy2(SETTINGS_PATH, backup_path)
                except Exception:
                    pass
        instance = cls()
        cls._apply_env_overrides(instance, set())
        discovered_models = get_available_vlm_models()
        if discovered_models:
            instance.selected_model_path = discovered_models[0][1]
            instance.vlm_model_variant = get_model_display_name(instance.selected_model_path)
        instance.save()
        return instance

# Singleton global de configurações
settings = UserSettings.load()
