"""
Provedor de IA Externa via API REST (Google Gemini, OpenAI/GPT, Anthropic/Claude, Ollama, Custom).
Comunicação HTTPS com sanitização de logs, retentativas e avisos de segurança institucional.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import os
import re
import json
import time
import base64
import logging
import urllib.request
import urllib.error
from typing import List, Dict, Any, Optional, Tuple

from src.engines.providers.base import BaseAIProvider

logger = logging.getLogger("AuditPDF.APIProvider")

DEFAULT_ENDPOINTS = {
    "gemini": "https://generativelanguage.googleapis.com",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "ollama": "http://localhost:11434/v1",
    "custom": "https://api.openai.com/v1",
}

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-sonnet-20241022",
    "ollama": "llama3.2-vision",
    "custom": "gpt-4o-mini",
}


def mask_secret(secret: str) -> str:
    """Mascara chaves de API para exibição segura sem vazamento em logs."""
    if not secret or len(secret) < 8:
        return "********"
    return f"{secret[:4]}...{secret[-4:]}"


def mask_url(url: str) -> str:
    """Mascara parâmetros sensíveis como ?key= na URL para logs."""
    return re.sub(r'key=([^&]+)', r'key=********', url)


class ExternalAPIProvider(BaseAIProvider):
    """Provedor para modelos de visão e linguagem externos via API HTTP."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout_seconds: int = 60,
        max_retries: int = 3,
        provider_type: str = "gemini",
    ):
        self.provider_type = (provider_type or "gemini").lower().strip()
        default_base = DEFAULT_ENDPOINTS.get(self.provider_type, "https://generativelanguage.googleapis.com")
        self.base_url = (base_url or default_base).rstrip("/")
        
        default_model = DEFAULT_MODELS.get(self.provider_type, "gemini-2.5-flash")
        self.model = model or default_model
        
        # Resolução resiliente da chave de API
        resolved_key = api_key
        if not resolved_key:
            if self.provider_type == "gemini":
                resolved_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            elif self.provider_type == "anthropic":
                resolved_key = os.environ.get("ANTHROPIC_API_KEY")
            elif self.provider_type in ("openai", "ollama", "custom"):
                resolved_key = os.environ.get("OPENAI_API_KEY")
            
            if not resolved_key:
                resolved_key = os.environ.get("AUDITPDF_API_KEY", "")

        self.api_key = resolved_key or ""
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    @property
    def is_local(self) -> bool:
        return False

    @property
    def provider_name(self) -> str:
        return f"API Externa [{self.provider_type.upper()}] ({self.model} @ {self.base_url})"

    def test_connection(self) -> Tuple[bool, str]:
        """Testa conectividade e credenciais com o endpoint da API externa."""
        if not self.api_key and self.provider_type not in ("ollama",):
            return False, f"Chave de API não informada para o provedor {self.provider_type}."

        clean_base = self.base_url.rstrip("/")

        try:
            if self.provider_type == "gemini":
                if "/v1beta" in clean_base or "/v1" in clean_base:
                    endpoint = f"{clean_base}/models"
                else:
                    endpoint = f"{clean_base}/v1beta/models"
                if self.api_key:
                    endpoint += f"?key={self.api_key}"
                headers = {"Content-Type": "application/json", "User-Agent": "AuditPDF-Desktop/1.0"}
                if self.api_key:
                    headers["x-goog-api-key"] = self.api_key
                req = urllib.request.Request(endpoint, headers=headers, method="GET")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if 200 <= resp.status < 300:
                        return True, f"Conexão com Google Gemini ({self.model}) estabelecida com sucesso."
                    return False, f"Resposta inesperada do Google Gemini: HTTP {resp.status}"

            elif self.provider_type == "anthropic":
                if "/v1" in clean_base:
                    endpoint = f"{clean_base}/messages"
                else:
                    endpoint = f"{clean_base}/v1/messages"
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "AuditPDF-Desktop/1.0",
                    "anthropic-version": "2023-06-01",
                    "x-api-key": self.api_key,
                }
                ping_payload = json.dumps({
                    "model": self.model,
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "ping"}]
                }).encode("utf-8")
                req = urllib.request.Request(endpoint, data=ping_payload, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if 200 <= resp.status < 300:
                        return True, f"Conexão com Anthropic Claude ({self.model}) estabelecida com sucesso."
                    return False, f"Resposta inesperada da Anthropic: HTTP {resp.status}"

            else:
                # OpenAI / Ollama / Custom
                if "/v1" in clean_base:
                    endpoint = f"{clean_base}/models"
                else:
                    endpoint = f"{clean_base}/v1/models"
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "AuditPDF-Desktop/1.0",
                }
                if self.api_key:
                    headers["Authorization"] = f"Bearer {self.api_key}"
                    headers["api-key"] = self.api_key
                req = urllib.request.Request(endpoint, headers=headers, method="GET")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if 200 <= resp.status < 300:
                        return True, f"Conexão com {self.provider_type.upper()} ({self.model}) estabelecida com sucesso."
                    return False, f"Resposta inesperada da API: HTTP {resp.status}"

        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return False, f"Falha de autenticação (HTTP {e.code}): Chave de API inválida ou sem permissão."
            if self.provider_type in ("ollama", "custom") and e.code == 404:
                return True, f"Endpoint acessível (HTTP {e.code})."
            error_msg = ""
            try:
                error_msg = e.read().decode("utf-8")
            except Exception:
                pass
            return False, f"Erro da API externa (HTTP {e.code}): {error_msg or e}"
        except Exception as ex:
            return False, f"Falha de rede ao conectar à API externa: {ex}"

    def transcribe_page(
        self,
        image_bytes: bytes,
        prompt: str = "",
        rules_prompt: str = "",
        thinking_mode: bool = False,
    ) -> str:
        """Envia imagem da página para a API externa e retorna o texto transcrito."""
        b64_img = base64.b64encode(image_bytes).decode("ascii")
        prompt_text = prompt or "Transcreva integralmente o conteúdo desta folha:"

        system_instruction = (
            "Você é um especialista em OCR e análise documental contábil do setor público.\n"
            "Transcreva com máxima fidelidade o documento da imagem preservando layout e dados.\n"
        )
        if rules_prompt:
            system_instruction += f"\nRegras Institucionais:\n{rules_prompt}"

        if self.provider_type == "gemini":
            return self._transcribe_gemini(b64_img, prompt_text, system_instruction)
        elif self.provider_type == "anthropic":
            return self._transcribe_anthropic(b64_img, prompt_text, system_instruction)
        else:
            return self._transcribe_openai_compatible(b64_img, prompt_text, system_instruction)

    def _transcribe_gemini(self, b64_img: str, prompt_text: str, system_instruction: str) -> str:
        clean_base = self.base_url.rstrip("/")
        if "/v1beta" in clean_base or "/v1" in clean_base:
            endpoint = f"{clean_base}/models/{self.model}:generateContent"
        else:
            endpoint = f"{clean_base}/v1beta/models/{self.model}:generateContent"
        
        if self.api_key:
            endpoint += f"?key={self.api_key}"

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AuditPDF-Desktop/1.0",
        }
        if self.api_key:
            headers["x-goog-api-key"] = self.api_key

        payload = {
            "system_instruction": {
                "parts": [{"text": system_instruction}]
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt_text},
                        {
                            "inline_data": {
                                "mime_type": "image/png",
                                "data": b64_img
                            }
                        }
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 4096
            }
        }

        resp_data = self._send_request_with_retries(endpoint, headers, payload)
        candidates = resp_data.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            text_parts = [p.get("text", "") for p in parts if "text" in p]
            return "\n".join(text_parts).strip()
        return ""

    def _transcribe_openai_compatible(self, b64_img: str, prompt_text: str, system_instruction: str) -> str:
        clean_base = self.base_url.rstrip("/")
        if clean_base.endswith("/chat/completions"):
            endpoint = clean_base
        elif "/v1" in clean_base:
            endpoint = f"{clean_base}/chat/completions"
        else:
            endpoint = f"{clean_base}/v1/chat/completions"

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AuditPDF-Desktop/1.0",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
            headers["api-key"] = self.api_key

        data_uri = f"data:image/png;base64,{b64_img}"
        user_content = [
            {"type": "text", "text": prompt_text},
            {"type": "image_url", "image_url": {"url": data_uri, "detail": "high"}},
        ]

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_content},
            ],
            "max_tokens": 4096,
            "temperature": 0.2,
        }

        resp_data = self._send_request_with_retries(endpoint, headers, payload)
        choices = resp_data.get("choices", [])
        if choices:
            msg = choices[0].get("message", {}).get("content", "")
            return msg.strip() if msg else ""
        return ""

    def _transcribe_anthropic(self, b64_img: str, prompt_text: str, system_instruction: str) -> str:
        clean_base = self.base_url.rstrip("/")
        if clean_base.endswith("/messages"):
            endpoint = clean_base
        elif "/v1" in clean_base:
            endpoint = f"{clean_base}/messages"
        else:
            endpoint = f"{clean_base}/v1/messages"

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AuditPDF-Desktop/1.0",
            "anthropic-version": "2023-06-01",
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key

        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "system": system_instruction,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": b64_img
                            }
                        },
                        {"type": "text", "text": prompt_text}
                    ]
                }
            ]
        }

        resp_data = self._send_request_with_retries(endpoint, headers, payload)
        content_blocks = resp_data.get("content", [])
        if isinstance(content_blocks, list):
            text_pieces = [
                b.get("text", "") for b in content_blocks if b.get("type") == "text" or "text" in b
            ]
            return "\n".join(text_pieces).strip()
        elif isinstance(content_blocks, str):
            return content_blocks.strip()
        return ""

    def locate_regions(self, image_bytes: bytes) -> List[Dict[str, Any]]:
        """Mapeamento de regiões via API externa (delega para OCR de página completa)."""
        return []

    def _send_request_with_retries(
        self, endpoint: str, headers: Dict[str, str], payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        json_data = json.dumps(payload).encode("utf-8")
        safe_endpoint = mask_url(endpoint)

        last_err = None
        for attempt in range(1, self.max_retries + 1):
            req = urllib.request.Request(
                endpoint, data=json_data, headers=headers, method="POST"
            )
            try:
                logger.info(
                    f"Enviando requisição à API externa {safe_endpoint} (tentativa {attempt}/{self.max_retries})..."
                )
                with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                    raw_body = resp.read().decode("utf-8")
                    return json.loads(raw_body)
            except urllib.error.HTTPError as he:
                last_err = he
                status = he.code
                error_body = ""
                try:
                    error_body = he.read().decode("utf-8")
                except Exception:
                    pass
                logger.warning(
                    f"Erro HTTP {status} da API externa ({safe_endpoint}) na tentativa {attempt}: {he} - {error_body[:200]}"
                )
                if status in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    sleep_time = (2 ** attempt) + 0.5
                    time.sleep(sleep_time)
                    continue
                raise RuntimeError(f"Erro da API Externa (HTTP {status}): {error_body or he}") from he
            except Exception as ex:
                last_err = ex
                logger.warning(
                    f"Falha de conexão com a API externa ({safe_endpoint}) na tentativa {attempt}: {ex}"
                )
                if attempt < self.max_retries:
                    time.sleep(2)
                    continue
                raise RuntimeError(f"Falha de comunicação com a API Externa: {ex}") from ex

        raise RuntimeError(f"Não foi possível concluir inferência via API: {last_err}")

    def _send_chat_completion(self, payload: Dict[str, Any]) -> str:
        """Legado para compatibilidade retroativa com código existente."""
        endpoint = f"{self.base_url}/chat/completions"
        headers = self._build_headers()
        resp_data = self._send_request_with_retries(endpoint, headers, payload)
        choices = resp_data.get("choices", [])
        if choices:
            msg = choices[0].get("message", {}).get("content", "")
            return msg.strip() if msg else ""
        return ""

    def _build_headers(self) -> Dict[str, str]:
        """Gera headers padrão conforme o tipo de provedor."""
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AuditPDF-Desktop/1.0",
        }
        if self.api_key:
            if self.provider_type == "gemini":
                headers["x-goog-api-key"] = self.api_key
            elif self.provider_type == "anthropic":
                headers["x-api-key"] = self.api_key
                headers["anthropic-version"] = "2023-06-01"
            else:
                headers["Authorization"] = f"Bearer {self.api_key}"
                headers["api-key"] = self.api_key
        return headers
