"""
Provedor de IA Externa via API REST (OpenAI, Azure, Gemini, Ollama, vLLM).
Comunicação HTTPS com sanitização de logs, retentativas e avisos de segurança.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import os
import json
import time
import base64
import logging
import urllib.request
import urllib.error
from typing import List, Dict, Any, Optional, Tuple

from src.engines.providers.base import BaseAIProvider

logger = logging.getLogger("AuditPDF.APIProvider")


def mask_secret(secret: str) -> str:
    """Mascara chaves de API para exibição segura sem vazamento em logs."""
    if not secret or len(secret) < 8:
        return "********"
    return f"{secret[:4]}...{secret[-4:]}"


class ExternalAPIProvider(BaseAIProvider):
    """Provedor para modelos de visão e linguagem externos via API HTTP."""

    def __init__(
        self,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o",
        api_key: Optional[str] = None,
        timeout_seconds: int = 60,
        max_retries: int = 3,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or os.environ.get("AUDITPDF_API_KEY", "")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    @property
    def is_local(self) -> bool:
        return False

    @property
    def provider_name(self) -> str:
        return f"API Externa ({self.model} @ {self.base_url})"

    def test_connection(self) -> Tuple[bool, str]:
        """Testa comunicação com o endpoint da API externa."""
        if not self.api_key:
            return False, "Chave de API não informada."

        endpoint = f"{self.base_url}/models"
        req = urllib.request.Request(endpoint, headers=self._build_headers(), method="GET")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    return True, f"Conexão com {self.base_url} estabelecida com sucesso."
                return False, f"Resposta inesperada da API: HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            # 404 pode significar que /models não existe no endpoint customizado, mas a chave é válida
            if e.code in (401, 403):
                return False, f"Falha de autenticação (HTTP {e.code}): Chave de API inválida ou sem permissão."
            return True, f"Endpoint acessível (HTTP {e.code})."
        except Exception as ex:
            return False, f"Falha de rede ao conectar à API: {ex}"

    def transcribe_page(
        self,
        image_bytes: bytes,
        prompt: str = "",
        rules_prompt: str = "",
        thinking_mode: bool = False,
    ) -> str:
        """Envia imagem da página para a API externa e retorna o texto transcrito."""
        b64_img = base64.b64encode(image_bytes).decode("ascii")
        data_uri = f"data:image/png;base64,{b64_img}"

        system_instruction = (
            "Você é um especialista em OCR e análise documental contábil do setor público.\n"
            "Transcreva com máxima fidelidade o documento da imagem preservando layout e dados.\n"
        )
        if rules_prompt:
            system_instruction += f"\nRegras Institucionais:\n{rules_prompt}"

        user_content = [
            {"type": "text", "text": prompt or "Transcreva integralmente o conteúdo desta folha:"},
            {"type": "image_url", "image_url": {"url": data_uri, "detail": "high"}},
        ]

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_content},
            ],
            "max_tokens": 2048,
            "temperature": 0.2,
        }

        return self._send_chat_completion(payload)

    def locate_regions(self, image_bytes: bytes) -> List[Dict[str, Any]]:
        """Mapeamento de regiões via API externa."""
        # Se a API for usada para OCR híbrido, podemos delegar ou retornar lista vazia para processamento de página completa
        return []

    def _build_headers(self) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AuditPDF-Desktop/1.0",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
            headers["api-key"] = self.api_key  # Compatibilidade Azure OpenAI
        return headers

    def _send_chat_completion(self, payload: Dict[str, Any]) -> str:
        endpoint = f"{self.base_url}/chat/completions"
        json_data = json.dumps(payload).encode("utf-8")

        last_err = None
        for attempt in range(1, self.max_retries + 1):
            req = urllib.request.Request(
                endpoint, data=json_data, headers=self._build_headers(), method="POST"
            )
            try:
                logger.info(
                    f"Enviando requisição à API externa {self.base_url} (tentativa {attempt}/{self.max_retries})..."
                )
                with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8"))
                    choices = resp_data.get("choices", [])
                    if choices:
                        msg = choices[0].get("message", {}).get("content", "")
                        return msg.strip()
                    return ""
            except urllib.error.HTTPError as he:
                last_err = he
                status = he.code
                logger.warning(f"Erro HTTP {status} da API externa na tentativa {attempt}: {he}")
                if status in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    sleep_time = (2 ** attempt) + 0.5
                    time.sleep(sleep_time)
                    continue
                error_body = ""
                try:
                    error_body = he.read().decode("utf-8")
                except Exception:
                    pass
                raise RuntimeError(f"Erro da API Externa (HTTP {status}): {error_body or he}") from he
            except Exception as ex:
                last_err = ex
                logger.warning(f"Falha de conexão com a API externa na tentativa {attempt}: {ex}")
                if attempt < self.max_retries:
                    time.sleep(2)
                    continue
                raise RuntimeError(f"Falha de comunicação com a API Externa: {ex}") from ex

        raise RuntimeError(f"Não foi possível concluir inferência via API: {last_err}")
