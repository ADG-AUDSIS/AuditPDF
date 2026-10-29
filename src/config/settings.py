"""
Gerenciamento de configurações e preferências do usuário com persistência JSON.
AuditPDF - CGM-Rio.
"""
import json
import logging
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field

from src.config.constants import SETTINGS_PATH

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
    selected_model_path: str = Field(default="models/4B.gguf", description="Caminho do modelo GGUF")
    vlm_acceleration: str = Field(default="auto", description="Aceleração de hardware VLM: auto, cpu ou gpu")
    vlm_model_variant: str = Field(default="4B", description="Variante do modelo VLM local (2B, 4B, 8B)")
    active_prompt_rules: List[str] = Field(
        default_factory=lambda: ["KEEP_LAYOUT", "STRIP_HEADERS", "TRANSCRIBE_HAND", "STANDARDIZE_CURR"],
        description="Códigos das regras institucionais ativas"
    )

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
                    return cls(**data)
            except Exception as e:
                logger.warning(f"Falha ao ler {SETTINGS_PATH}, recriando padrões: {e}")
        instance = cls()
        instance.save()
        return instance

# Singleton global de configurações
settings = UserSettings.load()
