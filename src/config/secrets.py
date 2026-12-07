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
Gerenciamento Seguro de Credenciais e Chaves de API (Secrets Manager).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Armazena segredos exclusivamente no Windows Credential Manager (keyring) com fallback DPAPI e variáveis de ambiente.
Nunca expõe segredos em logs ou texto plano.
"""
import base64
import ctypes
import json
import logging
import os
import threading
from typing import Optional

from src.config.constants import DATA_DIR
from src.utils.atomic_io import write_json_atomic

logger = logging.getLogger("AuditPDF.Secrets")

SERVICE_NAME = "AuditPDF_CGM_Rio"
DEFAULT_KEY_NAME = "external_ai_api_key"

# Lock reentrante e cache em memória para sessão ativa
_VAULT_LOCK = threading.RLock()
_IN_MEMORY_SECRETS: dict[str, str] = {}


# -----------------------------------------------------------------------------
# Estruturas DPAPI do Windows (Data Protection API) para Fallback Local Seguro
# Guardadas estritamente em os.name == "nt" para portabilidade Linux/macOS.
# -----------------------------------------------------------------------------
if os.name == "nt":
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    def _configure_dpapi_signatures():
        """Configura assinaturas ctypes explícitas 64-bit para DPAPI e LocalFree."""
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)
        ]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.POINTER(DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)
        ]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        return crypt32, kernel32

    _DPAPI_LIBS = _configure_dpapi_signatures()
else:
    DATA_BLOB = None  # type: ignore[assignment,misc]
    _DPAPI_LIBS = None


def _dpapi_protect(plaintext: str) -> Optional[str]:
    """Cifra dados usando a chave de usuário do Windows (DPAPI)."""
    if os.name != "nt" or _DPAPI_LIBS is None:
        return None

    try:
        crypt32, kernel32 = _DPAPI_LIBS
        data_bytes = plaintext.encode("utf-8")
        buf = ctypes.create_string_buffer(data_bytes)
        in_blob = DATA_BLOB(len(data_bytes), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out_blob = DATA_BLOB()

        if crypt32.CryptProtectData(ctypes.byref(in_blob), "AuditPDF_Secret", None, None, None, 0x1, ctypes.byref(out_blob)):
            try:
                encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            finally:
                if out_blob.pbData:
                    kernel32.LocalFree(out_blob.pbData)
            return base64.b64encode(encrypted).decode("ascii")
    except Exception as e:
        logger.debug(f"DPAPI protect fallback falhou: {e}")
    return None


def _dpapi_unprotect(ciphertext_b64: str) -> Optional[str]:
    """Decifra dados usando a chave de usuário do Windows (DPAPI)."""
    if os.name != "nt" or _DPAPI_LIBS is None:
        return None

    try:
        crypt32, kernel32 = _DPAPI_LIBS
        encrypted = base64.b64decode(ciphertext_b64.encode("ascii"))
        buf = ctypes.create_string_buffer(encrypted)
        in_blob = DATA_BLOB(len(encrypted), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out_blob = DATA_BLOB()

        if crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0x1, ctypes.byref(out_blob)):
            try:
                decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            finally:
                if out_blob.pbData:
                    kernel32.LocalFree(out_blob.pbData)
            return decrypted.decode("utf-8")
    except Exception as e:
        logger.debug(f"DPAPI unprotect fallback falhou: {e}")
    return None


def _get_vault_file():
    return DATA_DIR / ".vault.dat"


def _read_vault() -> dict[str, str]:
    vault_file = _get_vault_file()
    with _VAULT_LOCK:
        if vault_file.is_file():
            try:
                with open(vault_file, encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception as exc:
                logger.warning(f"Cofre DPAPI local corrompido ({vault_file}): {exc}. Criando backup antes de reiniciar.")
                try:
                    backup = vault_file.with_suffix(".dat.corrupt")
                    if not backup.exists():
                        vault_file.replace(backup)
                except OSError:
                    pass
        return {}


def _write_vault(vault: dict[str, str]) -> bool:
    vault_file = _get_vault_file()
    with _VAULT_LOCK:
        try:
            write_json_atomic(vault_file, vault, indent=2)
            if os.name != "nt":
                os.chmod(vault_file, 0o600)
            return True
        except Exception as e:
            logger.debug(f"Falha ao salvar no arquivo de cofre: {e}")
            return False


def _resolve_single_key(name: str) -> Optional[str]:
    """Tenta resolver uma chave específica por variáveis de ambiente, memória, keyring e vault."""
    # 1. Variáveis de ambiente (chaves específicas do provedor têm prioridade; genérica só para DEFAULT_KEY_NAME)
    env_keys = [
        name.upper(),
        f"AUDITPDF_{name.upper()}",
    ]
    low_name = name.lower()
    if "gemini" in low_name:
        env_keys.extend(["GEMINI_API_KEY", "GOOGLE_API_KEY"])
    elif "anthropic" in low_name or "claude" in low_name:
        env_keys.append("ANTHROPIC_API_KEY")
    elif "openai" in low_name or "gpt" in low_name:
        env_keys.append("OPENAI_API_KEY")
    elif name == DEFAULT_KEY_NAME:
        env_keys.append("AUDITPDF_API_KEY")

    with _VAULT_LOCK:
        for k in env_keys:
            val = os.environ.get(k)
            if val and val.strip():
                return val.strip()

        # 2. Cache em memória ativa
        if name in _IN_MEMORY_SECRETS and _IN_MEMORY_SECRETS[name]:
            return _IN_MEMORY_SECRETS[name]

        # 3. Windows Credential Manager (keyring)
        try:
            import keyring
            val = keyring.get_password(SERVICE_NAME, name)
            if val and val.strip():
                _IN_MEMORY_SECRETS[name] = val.strip()
                return val.strip()
        except Exception as e:
            logger.debug(f"Keyring falhou ao ler chave [{name}]: {e}")

        # 4. Cofre seguro DPAPI do Windows
        vault = _read_vault()
        enc_val = vault.get(name)
        if enc_val:
            dec = _dpapi_unprotect(enc_val)
            if dec and dec.strip():
                _IN_MEMORY_SECRETS[name] = dec.strip()
                return dec.strip()

    return None


def get_api_key(key_name: str = DEFAULT_KEY_NAME, fallback_default: bool = False) -> Optional[str]:
    """
    Recupera a chave de API segura respeitando isolamento estrito por provedor.
    Por padrão (fallback_default=False), nunca vaza a chave padrão do sistema para outro provedor.
    """
    resolved = _resolve_single_key(key_name)
    if resolved:
        return resolved

    if fallback_default and key_name != DEFAULT_KEY_NAME:
        return _resolve_single_key(DEFAULT_KEY_NAME)

    return None


def set_api_key(api_key: str, key_name: str = DEFAULT_KEY_NAME) -> bool:
    """Armazena a chave de API de forma cifrada e sincroniza em memória."""
    clean_key = (api_key or "").strip()
    if not clean_key:
        return delete_api_key(key_name)

    with _VAULT_LOCK:
        # 1. Atualiza memória ativa imediatamente (isolado na key_name solicitada)
        _IN_MEMORY_SECRETS[key_name] = clean_key

        success = False

        # 2. Grava no cofre de credenciais do sistema operacional via keyring
        try:
            import keyring
            keyring.set_password(SERVICE_NAME, key_name, clean_key)
            vault_label = "Windows Credential Manager" if os.name == "nt" else "cofre de credenciais do sistema"
            logger.info(f"Chave de API [{key_name}] salva no {vault_label}.")
            success = True
        except Exception as e:
            logger.warning(f"Keyring falhou ao gravar: {e}")

        # 3. Grava no cofre DPAPI do usuário como salvaguarda no Windows ou fallback quando keyring falhar
        if (not success) or os.name == "nt":
            enc_val = _dpapi_protect(clean_key)
            if enc_val:
                vault = _read_vault()
                vault[key_name] = enc_val
                if _write_vault(vault):
                    success = True

        return success


def delete_api_key(key_name: str = DEFAULT_KEY_NAME) -> bool:
    """Remove a chave de API de todos os armazenamentos e retorna False se a persistência falhar."""
    with _VAULT_LOCK:
        _IN_MEMORY_SECRETS.pop(key_name, None)
        ok = True

        try:
            import keyring
            keyring.delete_password(SERVICE_NAME, key_name)
        except Exception as exc:
            # Ignora ausência de chave no keyring; registra demais erros
            if "not found" not in str(exc).lower() and "passworddeleteerror" not in type(exc).__name__.lower():
                logger.debug(f"Keyring falhou ao remover chave [{key_name}]: {exc}")

        vault = _read_vault()
        if key_name in vault:
            vault.pop(key_name, None)
            if not _write_vault(vault):
                ok = False

        return ok
