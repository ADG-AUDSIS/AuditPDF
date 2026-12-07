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
Provedor de IA Externa via API REST (Google Gemini, OpenAI/GPT, Anthropic/Claude, Ollama, Custom).
Comunicação HTTPS com sanitização de logs, retentativas e avisos de segurança institucional.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import base64
import http.client
import io
import ipaddress
import json
import logging
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Optional
from urllib.parse import quote, urlparse

from src.config.constants import APP_VERSION
from src.engines.providers.base import BaseAIProvider
from src.engines.vlm.parsers import _extract_choice_text, get_document_language_spec

logger = logging.getLogger("AuditPDF.APIProvider")

# Limites de leitura defensivos contra respostas gigantes (OOM em endpoints customizados)
MAX_RESPONSE_BYTES = 10 * 1024 * 1024   # 10 MB para payloads JSON de resposta
MAX_ERROR_BODY_BYTES = 256 * 1024       # 256 KB para corpos de erro HTTP
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_BLOCKED_METADATA_HOSTS = frozenset({
    "metadata.google.internal",
    "metadata.goog",
    "metadata",
    "instance-data",
    "169.254.169.254",
})
_SENSITIVE_REDIRECT_HEADERS = frozenset({
    "authorization",
    "x-api-key",
    "x-goog-api-key",
    "api-key",
    "cookie",
    "proxy-authorization",
})
_NUMERIC_OR_SHORT_IPV4_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]+|\d+)(?:\.(?:0x[0-9a-f]+|0[0-7]+|\d+)){0,3}$", re.IGNORECASE)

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

FALLBACK_CANDIDATE_MODELS = {
    "gemini": [
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash-lite",
        "gemini-2.5-pro",
    ],
    "openai": [
        "gpt-4o-mini",
        "gpt-4o",
        "gpt-4.1-mini",
        "gpt-4.1",
    ],
    "anthropic": [
        "claude-3-5-sonnet-20241022",
        "claude-3-5-haiku-20241022",
        "claude-3-haiku-20240307",
    ],
    "ollama": [
        "llama3.2-vision",
        "qwen2.5vl",
        "llava",
    ],
    "custom": [
        "gpt-4o-mini",
        "gpt-4o",
    ],
}


def normalize_model_name(provider_type: str, model: Optional[str]) -> str:
    """Normaliza o identificador do modelo conforme o formato esperado pela API de cada provedor."""
    ptype = (provider_type or "gemini").lower().strip()
    default_model = DEFAULT_MODELS.get(ptype, "gemini-2.5-flash")
    raw = (model or "").strip()
    if not raw or raw.lower() in ("auto", "auto-detect", "auto-detectar", "default"):
        return default_model

    if ptype == "gemini":
        # Remove prefixo 'models/' ou '/' comum na documentação do Google AI Studio
        cleaned = re.sub(r"^(?:models/|/)+", "", raw, flags=re.IGNORECASE).strip()
        cleaned_lower = re.sub(r"[\s_]+", "-", cleaned.lower()).strip("-")

        # Entradas genéricas onde o usuário escreveu apenas o nome do provedor ou variante
        if cleaned_lower in ("", "gemini", "google", "google-gemini", "default", "auto", "flash"):
            return default_model
        if cleaned_lower == "pro":
            return "gemini-2.5-pro"

        # Caso tenha informado apenas a versão (ex: '2.5-flash', '2.0-flash', '1.5-pro')
        if re.match(r"^\d+(?:\.\d+)?-", cleaned_lower):
            cleaned_lower = f"gemini-{cleaned_lower}"
        elif re.match(r"^gemini\d", cleaned_lower):
            cleaned_lower = re.sub(r"^gemini(\d)", r"gemini-\1", cleaned_lower)

        # O endpoint GenerateContentRequest exige identificador válido (ex: gemini-2.5-flash)
        if not re.match(r"^[a-z0-9]+-[a-z0-9._-]+$", cleaned_lower):
            return default_model

        return cleaned_lower

    return raw


def mask_secret(secret: str) -> str:
    """Mascara chaves de API para exibição segura sem vazamento em logs."""
    if not secret or len(secret) < 8:
        return "********"
    return f"{secret[:4]}...{secret[-4:]}"


def mask_url(url: str) -> str:
    """Mascara userinfo e parâmetros sensíveis (?key=, ?token=, etc.) na URL para logs."""
    masked = re.sub(r"(https?://)([^/@\s]+)@", r"\1***:***@", str(url or ""), flags=re.IGNORECASE)
    masked = re.sub(
        r"([?&#](?:key|api_key|apikey|token|access_token|secret|auth|password)=)([^&#\s]+)",
        r"\1********",
        masked,
        flags=re.IGNORECASE,
    )
    return masked


_RE_BEARER_SECRET = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]{8,}", re.IGNORECASE)
_RE_GOOGLE_KEY = re.compile(r"AIza[0-9A-Za-z\-_]{15,}")
_RE_SK_KEY = re.compile(r"sk-[0-9A-Za-z\-_]{15,}")


def sanitize_error_message(msg: str, secret: str = "") -> str:
    """Sanitiza URLs, padrões conhecidos e ocorrências literais/URL-encoded de segredos."""
    sanitized = mask_url(str(msg or ""))
    if secret and len(secret) >= 6:
        masked_secret = mask_secret(secret)
        sanitized = sanitized.replace(secret, masked_secret)
        encoded_secret = quote(secret, safe="")
        if encoded_secret and encoded_secret != secret:
            sanitized = sanitized.replace(encoded_secret, masked_secret)
    sanitized = _RE_BEARER_SECRET.sub(r"\1********", sanitized)
    sanitized = _RE_GOOGLE_KEY.sub("AIza********", sanitized)
    sanitized = _RE_SK_KEY.sub("sk-********", sanitized)
    return sanitized


def _validate_resolved_ip(ip_obj: ipaddress._BaseAddress, host: str) -> None:
    """Valida um endereço IP resolvido contra regras anti-SSRF (bloqueia privados, CGNAT, link-local/IMDS, etc.)."""
    if getattr(ip_obj, "ipv4_mapped", None) is not None:
        ip_obj = ip_obj.ipv4_mapped
    if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast or ip_obj.is_reserved:
        raise ValueError(f"Endereço IP não permitido para API externa: '{host}'.")
    if ip_obj.is_loopback:
        if host not in _LOOPBACK_HOSTS:
            raise ValueError(f"Endereço loopback não autorizado: '{host}'.")
        return
    if ip_obj.is_private or not ip_obj.is_global:
        raise ValueError(f"Endereço IP privado ou não-público não permitido para API externa: '{host}'.")


def validate_external_url(url: str, *, resolve_dns: bool = False) -> str:
    """
    Valida o esquema e o host da URL antes de qualquer abertura de socket.
    - Bloqueia esquemas locais/inseguros (file://, ftp://, data://, etc.).
    - Bloqueia credenciais embutidas (userinfo), zone IDs IPv6, IPs numéricos/abreviados e hosts de metadados.
    - Bloqueia IPs link-local/IMDS/privados/CGNAT (100.64.0.0/10) e valida DNS quando `resolve_dns=True`.
    - Exige HTTPS para qualquer host remoto; permite HTTP apenas para loopback local.
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("URL da API externa não pode ser vazia.")
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    if scheme not in ("https", "http"):
        raise ValueError(
            f"Esquema de URL não permitido ('{scheme or 'vazio'}'). Use apenas 'https://' (ou 'http://' em localhost)."
        )
    if parsed.username or parsed.password:
        raise ValueError("URL da API externa não pode conter credenciais (userinfo).")
    if not parsed.netloc or not host:
        raise ValueError(f"URL da API externa inválida (host ausente): {mask_url(raw)}")
    if "%" in host or "%" in parsed.netloc:
        raise ValueError(f"Host com identificador de zona/escape inválido não permitido: '{host}'.")
    if host in _BLOCKED_METADATA_HOSTS or host.endswith((".internal", ".local")):
        raise ValueError(f"Host interno ou de metadados não permitido para API externa: '{host}'.")

    clean_host = host.strip("[]")
    try:
        ip = ipaddress.ip_address(clean_host)
    except ValueError:
        ip = None

    if ip is None and _NUMERIC_OR_SHORT_IPV4_RE.match(clean_host):
        try:
            packed = socket.inet_aton(clean_host)
            ip = ipaddress.IPv4Address(packed)
        except OSError as exc_ip:
            raise ValueError(f"Formato numérico de endereço IP inválido/não permitido: '{host}'.") from exc_ip

    if ip is not None:
        _validate_resolved_ip(ip, host)
    elif resolve_dns and host not in _LOOPBACK_HOSTS:
        port = parsed.port or (443 if scheme == "https" else 80)
        try:
            addr_infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError:
            addr_infos = []
        for _fam, _type, _proto, _canon, sockaddr in addr_infos:
            resolved_ip_str = str(sockaddr[0]).split("%", 1)[0]
            try:
                resolved_ip = ipaddress.ip_address(resolved_ip_str)
            except ValueError:
                continue
            _validate_resolved_ip(resolved_ip, host)

    if scheme == "http" and host not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"Conexão HTTP sem criptografia bloqueada para host remoto '{host}'. Use 'https://'."
        )
    return raw.rstrip("/")


_ORIG_URLOPEN = urllib.request.urlopen


class _ValidatedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Revalida redirecionamentos HTTP (anti-SSRF, bloqueio de downgrade e remoção de credenciais cross-origin)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _enforce_offline_lock()
        validate_external_url(newurl, resolve_dns=True)
        orig_parsed = urlparse(req.full_url)
        new_parsed = urlparse(newurl)
        orig_scheme = (orig_parsed.scheme or "").lower()
        new_scheme = (new_parsed.scheme or "").lower()
        if orig_scheme == "https" and new_scheme != "https":
            raise ValueError("Redirecionamento com downgrade HTTPS -> HTTP bloqueado por segurança.")
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is not None:
            same_origin = (
                orig_scheme == new_scheme
                and (orig_parsed.netloc or "").lower() == (new_parsed.netloc or "").lower()
            )
            if not same_origin:
                for hdr_name in list(new_req.headers.keys()):
                    if hdr_name.lower() in _SENSITIVE_REDIRECT_HEADERS:
                        del new_req.headers[hdr_name]
                for hdr_name in list(new_req.unredirected_hdrs.keys()):
                    if hdr_name.lower() in _SENSITIVE_REDIRECT_HEADERS:
                        del new_req.unredirected_hdrs[hdr_name]
        return new_req


_SAFE_HTTP_OPENER = urllib.request.build_opener(_ValidatedRedirectHandler())


def _enforce_offline_lock() -> None:
    """Impede qualquer chamada de rede externa quando strict_offline_lock estiver ativo."""
    from src.config.settings import settings

    if bool(getattr(settings, "strict_offline_lock", True)):
        raise PermissionError(
            "Modo 100% Offline ativo (strict_offline_lock=True): chamadas à API externa estão bloqueadas."
        )


def _read_bounded(stream: Any, max_bytes: int, raise_on_overflow: bool = True) -> bytes:
    """
    Lê no máximo `max_bytes` de um stream HTTP, protegendo a estação contra OOM.
    Compatível tanto com HTTPResponse real quanto com mocks simples em testes unitários.
    """
    limit = max(0, int(max_bytes))
    if isinstance(stream, (io.IOBase, http.client.HTTPResponse)):
        chunks: list[bytes] = []
        total = 0
        while total <= limit:
            step = min(65536, (limit + 1) - total)
            chunk = stream.read(step)
            if not chunk:
                break
            if not isinstance(chunk, (bytes, bytearray)):
                break
            b_chunk = bytes(chunk)
            chunks.append(b_chunk)
            total += len(b_chunk)
        data = b"".join(chunks)
    else:
        try:
            data = stream.read(limit + 1)
        except TypeError:
            data = stream.read()
        if not isinstance(data, (bytes, bytearray)):
            return b""
        data = bytes(data)

    if len(data) > limit:
        if raise_on_overflow:
            raise ValueError(
                f"Resposta da API externa excedeu o limite seguro de {limit // (1024 * 1024) or 1} MB."
            )
        return data[:limit]
    return data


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
        self.base_url = validate_external_url(base_url or default_base)

        raw_model = (model or "").strip()
        self._auto_detect_requested = (
            not raw_model
            or raw_model.lower() in ("auto", "auto-detect", "auto-detectar", "gemini", "google", "google-gemini", "default")
        )
        self.model = normalize_model_name(self.provider_type, model)
        self.detected_models: list[str] = []
        self.recommended_model: Optional[str] = None
        self._exhausted_models: set[str] = set()
        self.skipped_models: dict[str, str] = {}
        self._lock = threading.RLock()

        # Resolução explícita da chave de API (evita fallback silencioso quando string vazia "" é passada)
        if api_key is not None:
            resolved_key = api_key
        else:
            if self.provider_type == "gemini":
                resolved_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            elif self.provider_type == "anthropic":
                resolved_key = os.environ.get("ANTHROPIC_API_KEY")
            elif self.provider_type in ("openai", "ollama", "custom"):
                resolved_key = os.environ.get("OPENAI_API_KEY")
            else:
                resolved_key = None

            if not resolved_key:
                resolved_key = os.environ.get("AUDITPDF_API_KEY", "")

        self.api_key = resolved_key or ""
        try:
            timeout_val = float(timeout_seconds)
        except (TypeError, ValueError) as exc:
            raise ValueError("timeout_seconds deve ser um número positivo.") from exc
        if timeout_val <= 0:
            raise ValueError("timeout_seconds deve ser maior que zero.")
        self.timeout_seconds = timeout_val

        try:
            retries_val = int(max_retries)
        except (TypeError, ValueError) as exc:
            raise ValueError("max_retries deve ser um inteiro >= 1.") from exc
        if retries_val < 1:
            raise ValueError("max_retries deve ser >= 1.")
        self.max_retries = retries_val

    def _is_azure_endpoint(self) -> bool:
        host = (urlparse(self.base_url).hostname or "").lower()
        return "azure" in host or host.endswith(".openai.azure.com")

    @staticmethod
    def _detect_image_mime(image_bytes: bytes) -> str:
        if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if image_bytes.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
            return "image/webp"
        return "image/png"

    def _base_path(self) -> str:
        return urlparse(self.base_url.rstrip("/")).path.rstrip("/").lower()

    @property
    def is_local(self) -> bool:
        return False

    @property
    def provider_name(self) -> str:
        return f"API Externa [{self.provider_type.upper()}] ({self.model} @ {mask_url(self.base_url)})"

    def _models_endpoint_and_headers(self) -> tuple[str, dict[str, str]]:
        """Monta endpoint GET /models e cabeçalhos conforme o provedor configurado."""
        clean_base = self.base_url.rstrip("/")
        base_path = self._base_path()
        headers = {
            "Content-Type": "application/json",
            "User-Agent": f"AuditPDF-Desktop/{APP_VERSION}",
        }
        if self.provider_type == "gemini":
            if base_path.endswith("/v1beta") or base_path.endswith("/v1"):
                endpoint = f"{clean_base}/models"
            else:
                endpoint = f"{clean_base}/v1beta/models"
            if self.api_key:
                headers["x-goog-api-key"] = self.api_key
            return endpoint, headers

        if self.provider_type == "anthropic":
            if base_path.endswith("/v1"):
                endpoint = f"{clean_base}/models"
            else:
                endpoint = f"{clean_base}/v1/models"
            headers["anthropic-version"] = "2023-06-01"
            if self.api_key:
                headers["x-api-key"] = self.api_key
            return endpoint, headers

        # OpenAI / Ollama / Custom
        if base_path.endswith("/v1"):
            endpoint = f"{clean_base}/models"
        else:
            endpoint = f"{clean_base}/v1/models"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
            if self._is_azure_endpoint():
                headers["api-key"] = self.api_key
        return endpoint, headers

    _OPENAI_VISION_TOKENS: tuple[str, ...] = (
        "4o", "4.1", "4.5", "gpt-5", "o3", "o4",
        "vision", "-vl", "vl-", "vl:", "llava", "minicpm",
        "qwen2-vl", "qwen2.5-vl", "qwen3-vl", "qwen3.5", "qwen-vl",
        "gemma3", "nuextract", "pixtral", "internvl", "molmo",
        "phi-3-vision", "phi-4-multimodal", "llama-3.2-vision",
    )

    @classmethod
    def _model_rank_key(cls, provider_type: str, model_id: str) -> tuple[int, ...]:
        """Ordena modelos detectados priorizando geração multimodal estável e mais recente."""
        m = model_id.lower()
        if provider_type == "gemini":
            is_gemini = 1 if m.startswith("gemini") else 0
            is_not_exp = 0 if ("exp" in m or "experimental" in m) else 1
            is_stable = 0 if ("preview" in m or "exp" in m or "experimental" in m) else 1
            is_flash = 1 if "flash" in m else 0
            is_canonical = 0 if re.search(r"-\d{3}$", m) else 1
            ver_match = re.search(r"gemini-(\d+)(?:\.(\d+))?", m)
            major = int(ver_match.group(1)) if ver_match else (2 if "latest" in m else 0)
            minor = int(ver_match.group(2)) if (ver_match and ver_match.group(2)) else 0
            if "flash" in m and "lite" not in m:
                tier = 4
            elif "flash-lite" in m or "lite" in m:
                tier = 3
            elif "pro" in m:
                tier = 2
            else:
                tier = 1
            return (is_gemini, is_not_exp, is_stable, is_flash, major, minor, tier, is_canonical)

        if provider_type == "anthropic":
            ver_match = re.search(r"claude-(?:sonnet-|opus-|haiku-)?(\d+)(?:[.-](\d+))?", m)
            major = int(ver_match.group(1)) if ver_match else 0
            minor = int(ver_match.group(2)) if (ver_match and ver_match.group(2)) else 0
            tier = 3 if "sonnet" in m else (2 if "haiku" in m else 1)
            return (major, minor, tier)

        # OpenAI / Ollama / Custom
        vision_bonus = 1 if any(k in m for k in cls._OPENAI_VISION_TOKENS) else 0
        mini_bonus = 1 if "mini" in m else 0
        return (vision_bonus, mini_bonus)

    def _parse_models_response(self, raw_data: Any) -> list[str]:
        """Extrai e ranqueia IDs de modelos compatíveis a partir do JSON de /models."""
        if not isinstance(raw_data, dict):
            return []

        excluded = (
            "embedding", "aqa", "imagen", "veo", "tts", "whisper",
            "dall-e", "moderation", "babbage", "davinci", "native-audio",
            "realtime", "transcribe", "sora", "robotics", "computer-use", "lyria",
        )
        gemini_excluded = excluded + (
            "-image-preview", "-image-generation", "image-generation",
            "audio", "live", "learnlm", "gemma", "bisect", "bison",
        )
        candidates: list[str] = []

        if self.provider_type == "gemini":
            for item in raw_data.get("models", []) or []:
                if not isinstance(item, dict):
                    continue
                methods = item.get("supportedGenerationMethods")
                if isinstance(methods, list) and "generateContent" not in methods:
                    continue
                name = str(item.get("name", "")).strip()
                clean = re.sub(r"^models/", "", name, flags=re.IGNORECASE).strip()
                if not clean or any(tok in clean.lower() for tok in gemini_excluded):
                    continue
                if clean not in candidates:
                    candidates.append(clean)
        else:
            items = raw_data.get("data") or raw_data.get("models") or []
            for item in items:
                if isinstance(item, dict):
                    mid = str(item.get("id") or item.get("name") or "").strip()
                elif isinstance(item, str):
                    mid = item.strip()
                else:
                    continue
                if not mid or any(tok in mid.lower() for tok in excluded):
                    continue
                if mid not in candidates:
                    candidates.append(mid)

        candidates.sort(key=lambda m: self._model_rank_key(self.provider_type, m), reverse=True)
        return candidates

    def _select_best_model(
        self, available_models: list[str], exclude_models: Optional[set[str]] = None
    ) -> Optional[str]:
        """Seleciona o melhor modelo disponível na lista retornada pela API, ignorando esgotados/pulados."""
        excluded_set = (
            {m.lower() for m in (exclude_models or set())}
            | set(self._exhausted_models)
            | {k.lower() for k in self.skipped_models}
        )
        filtered = [m for m in available_models if m.lower() not in excluded_set]
        if not filtered:
            return None
        if not self._auto_detect_requested and self.model and self.model.lower() not in excluded_set:
            for m in filtered:
                if m.lower() == self.model.lower():
                    return m
        return filtered[0]

    def _open_url(self, req: urllib.request.Request, timeout: float):
        """Fronteira única de saída HTTP: valida trava offline e esquema/host/DNS antes de abrir socket."""
        _enforce_offline_lock()
        use_real_socket = urllib.request.urlopen is _ORIG_URLOPEN
        validate_external_url(req.full_url, resolve_dns=use_real_socket)
        if not use_real_socket:
            return urllib.request.urlopen(req, timeout=timeout)
        return _SAFE_HTTP_OPENER.open(req, timeout=timeout)

    def list_available_models(self) -> list[str]:
        """Consulta o provedor externo e retorna os modelos disponíveis para esta chave de API."""
        _enforce_offline_lock()
        if not self.api_key and self.provider_type not in ("ollama",):
            return []
        base_endpoint, headers = self._models_endpoint_and_headers()
        collected: list[str] = []
        seen: set[str] = set()
        page_token: Optional[str] = None
        try:
            for _page in range(5):
                sep = "&" if "?" in base_endpoint else "?"
                endpoint = (
                    f"{base_endpoint}{sep}pageToken={quote(page_token, safe='')}"
                    if page_token
                    else base_endpoint
                )
                req = urllib.request.Request(endpoint, headers=headers, method="GET")
                with self._open_url(req, timeout=min(10, self.timeout_seconds)) as resp:
                    if not (200 <= resp.status < 300):
                        break
                    raw_bytes = _read_bounded(resp, MAX_RESPONSE_BYTES, raise_on_overflow=True)
                    if not raw_bytes:
                        break
                    data = json.loads(raw_bytes.decode("utf-8"))
                    page_models = self._parse_models_response(data)
                    for m in page_models:
                        if m not in seen:
                            seen.add(m)
                            collected.append(m)
                    next_tok = data.get("nextPageToken") if isinstance(data, dict) else None
                    if self.provider_type == "gemini" and isinstance(next_tok, str) and next_tok.strip():
                        page_token = next_tok.strip()
                    else:
                        break
            if collected:
                collected.sort(key=lambda m: self._model_rank_key(self.provider_type, m), reverse=True)
                with self._lock:
                    self.detected_models = list(collected)
            return collected
        except (json.JSONDecodeError, UnicodeDecodeError) as exc_parse:
            logger.warning(f"Resposta inválida ao listar modelos em {mask_url(base_endpoint)}: {sanitize_error_message(str(exc_parse), self.api_key)}")
            return []
        except (PermissionError, ValueError):
            raise
        except Exception as exc:
            logger.warning(f"Falha ao listar modelos em {mask_url(base_endpoint)}: {sanitize_error_message(str(exc), self.api_key)}")
            return []

    def _build_generation_endpoint_and_headers(
        self, model_name: Optional[str] = None
    ) -> tuple[str, dict[str, str]]:
        """Monta endpoint de geração e cabeçalhos HTTP conforme o provedor configurado."""
        target_model = (model_name or self.model).strip()
        clean_base = self.base_url.rstrip("/")
        base_path = self._base_path()
        headers = {
            "Content-Type": "application/json",
            "User-Agent": f"AuditPDF-Desktop/{APP_VERSION}",
        }
        if self.provider_type == "gemini":
            clean_model = normalize_model_name("gemini", target_model)
            if base_path.endswith("/v1beta") or base_path.endswith("/v1"):
                endpoint = f"{clean_base}/models/{clean_model}:generateContent"
            else:
                endpoint = f"{clean_base}/v1beta/models/{clean_model}:generateContent"
            if self.api_key:
                headers["x-goog-api-key"] = self.api_key
            return endpoint, headers

        if self.provider_type == "anthropic":
            if base_path.endswith("/messages"):
                endpoint = clean_base
            elif base_path.endswith("/v1"):
                endpoint = f"{clean_base}/messages"
            else:
                endpoint = f"{clean_base}/v1/messages"
            headers["anthropic-version"] = "2023-06-01"
            if self.api_key:
                headers["x-api-key"] = self.api_key
            return endpoint, headers

        if base_path.endswith("/chat/completions"):
            endpoint = clean_base
        elif base_path.endswith("/v1"):
            endpoint = f"{clean_base}/chat/completions"
        else:
            endpoint = f"{clean_base}/v1/chat/completions"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
            if self._is_azure_endpoint():
                headers["api-key"] = self.api_key
        return endpoint, headers

    def probe_model(self, model_name: str, timeout: float = 6.0) -> tuple[bool, str]:
        """
        Testa rapidamente se um modelo aceita geração real no momento,
        detectando erros de quota esgotada (429), alta demanda/sobrecarga (503/529), timeout ou indisponibilidade.
        """
        endpoint, headers = self._build_generation_endpoint_and_headers(model_name)
        if self.provider_type == "gemini":
            payload: dict[str, Any] = {
                "contents": [{"role": "user", "parts": [{"text": "ping"}]}],
                "generationConfig": {"temperature": 0.0, "maxOutputTokens": 8},
            }
        elif self.provider_type == "anthropic":
            payload = {
                "model": model_name,
                "max_tokens": 1,
                "messages": [{"role": "user", "content": "ping"}],
            }
        else:
            payload = {
                "model": model_name,
                "max_tokens": 1,
                "temperature": 0.0,
                "messages": [{"role": "user", "content": "ping"}],
            }

        json_data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(endpoint, data=json_data, headers=headers, method="POST")
        try:
            with self._open_url(req, timeout=min(timeout, float(self.timeout_seconds))) as resp:
                if 200 <= resp.status < 300:
                    return True, "OK"
                return False, f"MODEL_ERROR: HTTP {resp.status}"
        except PermissionError:
            raise
        except urllib.error.HTTPError as e:
            error_body = ""
            try:
                error_body = _read_bounded(e, MAX_ERROR_BODY_BYTES, raise_on_overflow=False).decode(
                    "utf-8", errors="replace"
                )
            except Exception:
                pass
            safe_body = sanitize_error_message(error_body, self.api_key)
            low_body = safe_body.lower()
            if e.code == 401 or "api_key_invalid" in low_body or "invalid api key" in low_body:
                return False, f"AUTH_ERROR: HTTP {e.code}"
            return False, f"MODEL_ERROR: HTTP {e.code}: {safe_body[:160]}"
        except TimeoutError as to_ex:
            safe_to = sanitize_error_message(str(to_ex), self.api_key)
            return False, f"MODEL_ERROR: Timeout ({safe_to})"
        except Exception as ex:
            reason = getattr(ex, "reason", None)
            safe_ex = sanitize_error_message(str(ex), self.api_key)
            low_ex = safe_ex.lower()
            if (
                isinstance(reason, (TimeoutError, socket.timeout))
                or "timed out" in low_ex
                or "timeout" in low_ex
            ):
                return False, f"MODEL_ERROR: Timeout ({safe_ex})"
            return False, f"NETWORK_ERROR: {safe_ex}"

    def auto_detect_model(
        self,
        force: bool = False,
        exclude_models: Optional[set[str]] = None,
        probe: bool = True,
    ) -> Optional[str]:
        """Consulta a API e seleciona automaticamente o melhor modelo operacional para a chave atual."""
        _enforce_offline_lock()
        models = self.list_available_models()
        if models:
            self.detected_models = list(models)
        elif self.api_key or self.provider_type == "ollama":
            models = list(FALLBACK_CANDIDATE_MODELS.get(self.provider_type, []))
        if not models:
            return None

        combined_exclude = (
            {m.lower() for m in (exclude_models or set())}
            | set(self._exhausted_models)
            | {k.lower() for k in self.skipped_models}
        )
        candidates = [m for m in models if m.lower() not in combined_exclude]
        if not candidates:
            return None

        if not force and not self._auto_detect_requested:
            current_match = next((m for m in candidates if m.lower() == self.model.lower()), None)
            if current_match:
                if not probe:
                    return current_match
                candidates = [current_match] + [m for m in candidates if m != current_match]

        should_probe = bool(probe)

        if should_probe:
            failed: list[str] = []
            aborted = False

            for cand in candidates[:12]:
                ok, detail = self.probe_model(cand)
                if ok:
                    with self._lock:
                        self._exhausted_models.discard(cand.lower())
                        for k_skip in [k for k in self.skipped_models if k.lower() == cand.lower()]:
                            self.skipped_models.pop(k_skip, None)
                        self.model = cand
                        self._auto_detect_requested = False
                        failed_lower = (
                            {f.lower() for f in failed}
                            | set(self._exhausted_models)
                            | {k.lower() for k in self.skipped_models}
                        )
                        base_list = self.detected_models or list(models)
                        remaining = [
                            m for m in base_list
                            if m.lower() != cand.lower() and m.lower() not in failed_lower
                        ]
                        failed_ordered = [m for m in base_list if m.lower() in failed_lower]
                        for f_m in failed:
                            if not any(x.lower() == f_m.lower() for x in failed_ordered):
                                failed_ordered.append(f_m)
                        self.detected_models = [cand] + remaining + failed_ordered
                    return cand

                if detail.startswith("AUTH_ERROR:") or (
                    detail.startswith("NETWORK_ERROR:") and len(failed) == 0
                ):
                    logger.warning(f"Sondagem de modelo interrompida ({cand}): {detail}")
                    aborted = True
                    break

                logger.info(f"Modelo '{cand}' indisponível na sondagem ({detail}); testando próximo...")
                with self._lock:
                    self._exhausted_models.add(cand.lower())
                    self.skipped_models[cand] = detail
                failed.append(cand)

            if aborted:
                return None

            with self._lock:
                failed_lower = (
                    {f.lower() for f in failed}
                    | set(self._exhausted_models)
                    | {k.lower() for k in self.skipped_models}
                )
                base_list = self.detected_models or list(models)
                remaining = [m for m in base_list if m.lower() not in failed_lower]
                failed_ordered = [m for m in base_list if m.lower() in failed_lower]
                self.detected_models = remaining + failed_ordered

                unprobed = [m for m in candidates[12:] if m.lower() not in failed_lower]
                if unprobed:
                    self.model = unprobed[0]
                    self._auto_detect_requested = False
                    return unprobed[0]
            return None

        best = self._select_best_model(models, exclude_models=combined_exclude)
        if best:
            self.model = best
            self._auto_detect_requested = False
        return best

    def _read_models_from_response(self, resp: Any, update_model: bool = True) -> list[str]:
        """Tenta ler e ranquear modelos de uma resposta HTTP GET /models sem falhar em mocks."""
        try:
            raw_bytes = _read_bounded(resp, MAX_RESPONSE_BYTES, raise_on_overflow=True)
            if not raw_bytes:
                return []
            data = json.loads(raw_bytes.decode("utf-8"))
            models = self._parse_models_response(data)
            if models:
                self.detected_models = models
                best = self._select_best_model(models)
                if best:
                    self.recommended_model = best
                    if update_model and (
                        self._auto_detect_requested or not any(m.lower() == self.model.lower() for m in models)
                    ):
                        self.model = best
                        self._auto_detect_requested = False
            return models
        except Exception as exc:
            logger.warning(
                f"Falha ao interpretar resposta de /models: {sanitize_error_message(str(exc), self.api_key)}"
            )
            return []

    def test_connection(self) -> tuple[bool, str]:
        """Testa conectividade, credenciais e auto-detecta os modelos disponíveis na API externa."""
        try:
            _enforce_offline_lock()
            validate_external_url(self.base_url)
        except (PermissionError, ValueError) as guard_ex:
            return False, sanitize_error_message(str(guard_ex), self.api_key)

        if not self.api_key and self.provider_type not in ("ollama",):
            return False, f"Chave de API não informada para o provedor {self.provider_type}."

        try:
            if self.provider_type == "gemini":
                endpoint, headers = self._models_endpoint_and_headers()
                req = urllib.request.Request(endpoint, headers=headers, method="GET")
                with self._open_url(req, timeout=10) as resp:
                    if 200 <= resp.status < 300:
                        models = self._read_models_from_response(resp, update_model=False)
                        shown_model = self.recommended_model or self.model
                        extra = f" ({len(models)} modelos detectados)" if models else ""
                        return True, f"Conexão com Google Gemini ({shown_model}) estabelecida com sucesso{extra}."
                    return False, f"Resposta inesperada do Google Gemini: HTTP {resp.status}"

            elif self.provider_type == "anthropic":
                # Tenta auto-detecção via /v1/models antes do ping em /v1/messages
                try:
                    self.auto_detect_model(force=False, probe=False)
                except PermissionError:
                    raise
                except Exception as exc_det:
                    logger.debug(
                        f"Auto-detecção prévia no ping Anthropic ignorada: "
                        f"{sanitize_error_message(str(exc_det), self.api_key)}"
                    )

                endpoint, headers = self._build_generation_endpoint_and_headers(self.model)
                ping_payload = json.dumps({
                    "model": self.model,
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "ping"}]
                }).encode("utf-8")
                req = urllib.request.Request(endpoint, data=ping_payload, headers=headers, method="POST")
                with self._open_url(req, timeout=10) as resp:
                    if 200 <= resp.status < 300:
                        return True, f"Conexão com Anthropic Claude ({self.model}) estabelecida com sucesso."
                    return False, f"Resposta inesperada da Anthropic: HTTP {resp.status}"

            else:
                # OpenAI / Ollama / Custom
                endpoint, headers = self._models_endpoint_and_headers()
                req = urllib.request.Request(endpoint, headers=headers, method="GET")
                with self._open_url(req, timeout=10) as resp:
                    if 200 <= resp.status < 300:
                        models = self._read_models_from_response(resp, update_model=False)
                        shown_model = self.recommended_model or self.model
                        extra = f" ({len(models)} modelos detectados)" if models else ""
                        return True, f"Conexão com {self.provider_type.upper()} ({shown_model}) estabelecida com sucesso{extra}."
                    return False, f"Resposta inesperada da API: HTTP {resp.status}"

        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return False, f"Falha de autenticação (HTTP {e.code}): Chave de API inválida ou sem permissão."
            error_msg = ""
            try:
                error_msg = _read_bounded(e, MAX_ERROR_BODY_BYTES, raise_on_overflow=False).decode(
                    "utf-8", errors="replace"
                )
            except Exception:
                pass
            safe_err = sanitize_error_message(error_msg or str(e), self.api_key)
            return False, f"Erro da API externa (HTTP {e.code}): {safe_err}"
        except Exception as ex:
            safe_ex = sanitize_error_message(str(ex), self.api_key)
            return False, f"Falha de rede ao conectar à API externa: {safe_ex}"

    @staticmethod
    def _is_model_error(err_msg: str) -> bool:
        """Identifica erros HTTP 400/404 causados por nome de modelo inválido ou indisponível na chave."""
        low = (err_msg or "").lower()
        if "http 404" in low:
            return True
        return "http 400" in low and any(
            k in low for k in ("model", "not found", "not supported", "invalid_argument", "unexpected model")
        )

    @staticmethod
    def _is_quota_or_demand_error(err_msg: str) -> bool:
        """Identifica erros de limite de quota, taxa, sobrecarga ou alta demanda na API."""
        low = (err_msg or "").lower()
        tokens = (
            "http 429",
            "resource_exhausted",
            "quota",
            "rate limit",
            "too many requests",
            "http 503",
            "http 529",
            "http 500",
            "http 502",
            "http 504",
            "unavailable",
            "overloaded",
            "high demand",
            "capacity",
            "service unavailable",
        )
        return any(tok in low for tok in tokens)

    @staticmethod
    def _is_recoverable_model_error(err_msg: str) -> bool:
        """Indica se o erro permite failover automático para outro modelo disponível."""
        return (
            ExternalAPIProvider._is_model_error(err_msg)
            or ExternalAPIProvider._is_quota_or_demand_error(err_msg)
        )

    def _dispatch_transcribe(
        self,
        b64_img: str,
        prompt_text: str,
        system_instruction: str,
        mime_type: str = "image/png",
        thinking_mode: bool = False,
    ) -> str:
        if self.provider_type == "gemini":
            return self._transcribe_gemini(
                b64_img, prompt_text, system_instruction, mime_type=mime_type, thinking_mode=thinking_mode
            )
        elif self.provider_type == "anthropic":
            return self._transcribe_anthropic(
                b64_img, prompt_text, system_instruction, mime_type=mime_type
            )
        return self._transcribe_openai_compatible(
            b64_img, prompt_text, system_instruction, mime_type=mime_type
        )

    def transcribe_page(
        self,
        image_bytes: bytes,
        prompt: str = "",
        rules_prompt: str = "",
        thinking_mode: Optional[bool] = None,
        lang: str = "por",
    ) -> str:
        """Envia imagem da página para a API externa e retorna o texto transcrito, com failover automático."""
        _enforce_offline_lock()
        if not image_bytes:
            raise ValueError("Imagem em bytes vazia para transcrição.")
        eff_thinking = bool(thinking_mode)
        mime_type = self._detect_image_mime(image_bytes)

        lang_name, _ = get_document_language_spec(lang)

        b64_img = base64.b64encode(image_bytes).decode("ascii")
        prompt_text = prompt or f"Transcribe the full content of this page verbatim in {lang_name}:"

        system_instruction = (
            "You are a specialist in public-sector document OCR and accounting analysis.\n"
            f"Language rule: The document is in {lang_name}. Transcribe with maximum fidelity in {lang_name} "
            "without translating, preserving layout and data.\n"
        )
        if rules_prompt:
            system_instruction += f"\nInstitutional Guidelines:\n{rules_prompt}"

        with self._lock:
            need_detect = self._auto_detect_requested
        if need_detect:
            try:
                self.auto_detect_model(force=False, probe=False)
            except Exception as ex:
                logger.debug(f"Auto-detecção prévia de modelo ignorada: {sanitize_error_message(str(ex), self.api_key)}")

        orig_model = self.model
        try:
            return self._dispatch_transcribe(
                b64_img, prompt_text, system_instruction, mime_type=mime_type, thinking_mode=eff_thinking
            )
        except RuntimeError as err:
            if not self._is_recoverable_model_error(str(err)):
                raise

            with self._lock:
                failed_model = self.model
                self._exhausted_models.add(failed_model.lower())
                self.skipped_models[failed_model] = str(err)[:160]
                tried: set[str] = {failed_model.lower()} | set(self._exhausted_models)
                known_models = list(self.detected_models or [])

            if not known_models:
                try:
                    known_models = self.list_available_models()
                except Exception as det_ex:
                    logger.debug(f"Falha ao listar modelos alternativos: {sanitize_error_message(str(det_ex), self.api_key)}")

            candidate_queue: list[str] = []
            seen_lower: set[str] = set()
            fallback_list = FALLBACK_CANDIDATE_MODELS.get(self.provider_type, [])
            for m in list(known_models) + list(fallback_list):
                clean_m = (m or "").strip()
                low_m = clean_m.lower()
                if not clean_m or low_m in seen_lower or low_m in tried:
                    continue
                seen_lower.add(low_m)
                candidate_queue.append(clean_m)

            last_err: RuntimeError = err
            for candidate in candidate_queue[:5]:
                tried.add(candidate.lower())
                with self._lock:
                    prev_model = self.model
                    self.model = candidate
                    self._auto_detect_requested = False
                logger.warning(
                    f"Modelo '{prev_model}' indisponível ({last_err}); "
                    f"alternando automaticamente para '{candidate}'."
                )
                try:
                    return self._dispatch_transcribe(
                        b64_img, prompt_text, system_instruction, mime_type=mime_type, thinking_mode=eff_thinking
                    )
                except RuntimeError as fb_err:
                    last_err = fb_err
                    if not self._is_recoverable_model_error(str(fb_err)):
                        with self._lock:
                            self.model = orig_model
                        raise
                    with self._lock:
                        self._exhausted_models.add(candidate.lower())
                        self.skipped_models[candidate] = str(fb_err)[:160]

            with self._lock:
                self.model = orig_model
            raise last_err from err

    def _transcribe_gemini(
        self,
        b64_img: str,
        prompt_text: str,
        system_instruction: str,
        mime_type: str = "image/png",
        thinking_mode: bool = False,
    ) -> str:
        endpoint, headers = self._build_generation_endpoint_and_headers(self.model)

        gen_cfg: dict[str, Any] = {
            "temperature": 0.4 if thinking_mode else 0.2,
            "maxOutputTokens": 4096,
        }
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
                                "mime_type": mime_type,
                                "data": b64_img
                            }
                        }
                    ]
                }
            ],
            "generationConfig": gen_cfg,
        }

        resp_data = self._send_request_with_retries(endpoint, headers, payload)
        if not isinstance(resp_data, dict):
            return ""
        feedback = resp_data.get("promptFeedback")
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise RuntimeError(f"Conteúdo bloqueado pelo provedor Gemini: {feedback.get('blockReason')}")
        candidates = resp_data.get("candidates") or []
        if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict):
            finish_reason = str(candidates[0].get("finishReason") or "").upper()
            if finish_reason in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT"):
                raise RuntimeError(f"Resposta bloqueada pelo filtro Gemini ({finish_reason}).")
            content_obj = candidates[0].get("content")
            parts = content_obj.get("parts") if isinstance(content_obj, dict) else []
            if not isinstance(parts, list):
                parts = []
            text_parts = [
                str(p.get("text") or "")
                for p in parts
                if isinstance(p, dict) and "text" in p and p.get("text") is not None and not p.get("thought")
            ]
            return "\n".join(text_parts).strip()
        return ""

    def _transcribe_openai_compatible(
        self,
        b64_img: str,
        prompt_text: str,
        system_instruction: str,
        mime_type: str = "image/png",
    ) -> str:
        endpoint, headers = self._build_generation_endpoint_and_headers(self.model)

        data_uri = f"data:{mime_type};base64,{b64_img}"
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
        if not isinstance(resp_data, dict):
            return ""
        choices = resp_data.get("choices")
        if isinstance(choices, list) and choices:
            first_choice = choices[0]
            if isinstance(first_choice, dict):
                msg_obj = first_choice.get("message")
                if isinstance(msg_obj, dict) and msg_obj.get("refusal"):
                    raise RuntimeError(f"Provedor recusou transcrição: {msg_obj.get('refusal')}")
            msg, _ = _extract_choice_text(resp_data)
            return msg.strip() if msg else ""
        return ""

    def _transcribe_anthropic(
        self,
        b64_img: str,
        prompt_text: str,
        system_instruction: str,
        mime_type: str = "image/png",
    ) -> str:
        endpoint, headers = self._build_generation_endpoint_and_headers(self.model)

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
                                "media_type": mime_type,
                                "data": b64_img
                            }
                        },
                        {"type": "text", "text": prompt_text}
                    ]
                }
            ]
        }

        resp_data = self._send_request_with_retries(endpoint, headers, payload)
        if not isinstance(resp_data, dict):
            return ""
        if str(resp_data.get("stop_reason") or "").lower() == "refusal":
            raise RuntimeError("Provedor Anthropic recusou a transcrição (refusal).")
        content_blocks = resp_data.get("content", [])
        if isinstance(content_blocks, list):
            text_pieces = [
                str(b.get("text") or "")
                for b in content_blocks
                if isinstance(b, dict) and (b.get("type") == "text" or "text" in b)
            ]
            return "\n".join(p for p in text_pieces if p).strip()
        elif isinstance(content_blocks, str):
            return content_blocks.strip()
        return ""

    def locate_regions(self, image_bytes: bytes) -> list[dict[str, Any]]:
        """Mapeamento de regiões via API externa (delega para OCR de página completa)."""
        return []

    def _send_request_with_retries(
        self, endpoint: str, headers: dict[str, str], payload: dict[str, Any]
    ) -> dict[str, Any]:
        _enforce_offline_lock()
        validate_external_url(endpoint)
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
                with self._open_url(req, timeout=self.timeout_seconds) as resp:
                    raw_body = _read_bounded(resp, MAX_RESPONSE_BYTES, raise_on_overflow=True).decode("utf-8")
                    return json.loads(raw_body)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc_parse:
                last_err = exc_parse
                logger.warning(
                    f"Resposta JSON truncada/inválida de {safe_endpoint} na tentativa {attempt}: "
                    f"{sanitize_error_message(str(exc_parse), self.api_key)}"
                )
                if attempt < self.max_retries:
                    time.sleep(min(2.0 * attempt, 5.0))
                    continue
                raise RuntimeError(
                    f"Resposta inválida da API externa após {self.max_retries} tentativas: "
                    f"{sanitize_error_message(str(exc_parse), self.api_key)}"
                ) from exc_parse
            except (PermissionError, ValueError):
                raise
            except urllib.error.HTTPError as he:
                last_err = he
                status = he.code
                error_body = ""
                try:
                    error_body = _read_bounded(he, MAX_ERROR_BODY_BYTES, raise_on_overflow=False).decode(
                        "utf-8", errors="replace"
                    )
                except Exception as exc_read:
                    logger.debug(
                        f"Falha ao ler corpo de erro HTTP {status}: "
                        f"{sanitize_error_message(str(exc_read), self.api_key)}"
                    )
                safe_he = sanitize_error_message(str(he), self.api_key)
                safe_body = sanitize_error_message(error_body, self.api_key)
                logger.warning(
                    f"Erro HTTP {status} da API externa ({safe_endpoint}) na tentativa {attempt}: {safe_he} - {safe_body[:200]}"
                )
                if status in (429, 503, 529) and attempt < self.max_retries:
                    retry_after = 0.0
                    try:
                        hdr_val = he.headers.get("Retry-After") if he.headers else None
                        if hdr_val is not None:
                            retry_after = max(0.0, float(str(hdr_val).strip()))
                    except Exception:
                        retry_after = 0.0
                    sleep_time = min(2.0, retry_after) if retry_after > 0 else min(1.5, 0.25 * attempt)
                    time.sleep(sleep_time)
                    continue
                if status in (400, 404, 429, 503, 529):
                    raise RuntimeError(f"Erro da API Externa (HTTP {status}): {safe_body or safe_he}") from he
                if status in (500, 502, 504) and attempt < self.max_retries:
                    sleep_time = (2 ** attempt) + 0.5
                    time.sleep(sleep_time)
                    continue
                raise RuntimeError(f"Erro da API Externa (HTTP {status}): {safe_body or safe_he}") from he
            except Exception as ex:
                last_err = ex
                safe_ex = sanitize_error_message(str(ex), self.api_key)
                logger.warning(
                    f"Falha de conexão com a API externa ({safe_endpoint}) na tentativa {attempt}: {safe_ex}"
                )
                if attempt < self.max_retries:
                    time.sleep(2)
                    continue
                raise RuntimeError(f"Falha de comunicação com a API Externa: {safe_ex}") from ex

        safe_last = sanitize_error_message(str(last_err), self.api_key)
        raise RuntimeError(f"Não foi possível concluir inferência via API: {safe_last}")
