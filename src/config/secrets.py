"""
Gerenciamento Seguro de Credenciais e Chaves de API (Secrets Manager).
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Armazena segredos exclusivamente no Windows Credential Manager (keyring) ou lê de variáveis de ambiente.
Nunca persiste chaves de API em arquivos texto, JSON de configurações ou SQLite.
"""
import os
import logging
from typing import Optional

logger = logging.getLogger("AuditPDF.Secrets")

SERVICE_NAME = "AuditPDF_CGM_Rio"
DEFAULT_KEY_NAME = "external_ai_api_key"


def get_api_key(key_name: str = DEFAULT_KEY_NAME) -> Optional[str]:
    """
    Recupera a chave de API segura.
    Ordem de precedência:
      1. Variável de ambiente (ex: AUDITPDF_API_KEY)
      2. Windows Credential Manager via biblioteca keyring
    """
    env_val = os.environ.get("AUDITPDF_API_KEY")
    if env_val and env_val.strip():
        return env_val.strip()

    try:
        import keyring
        val = keyring.get_password(SERVICE_NAME, key_name)
        return val.strip() if val else None
    except Exception as e:
        logger.debug(f"Keyring não disponível ou falha ao ler chave: {e}")
        return None


def set_api_key(api_key: str, key_name: str = DEFAULT_KEY_NAME) -> bool:
    """Armazena a chave de API no Windows Credential Manager de forma cifrada."""
    if not api_key:
        return delete_api_key(key_name)

    try:
        import keyring
        keyring.set_password(SERVICE_NAME, key_name, api_key.strip())
        logger.info("Chave de API salva com sucesso no cofre de credenciais do sistema operacional.")
        return True
    except Exception as e:
        logger.warning(f"Não foi possível salvar no keyring: {e}")
        return False


def delete_api_key(key_name: str = DEFAULT_KEY_NAME) -> bool:
    """Remove a chave de API do cofre de credenciais."""
    try:
        import keyring
        keyring.delete_password(SERVICE_NAME, key_name)
        logger.info("Chave de API removida do cofre de credenciais.")
        return True
    except Exception as e:
        logger.debug(f"Aviso ao remover chave do keyring: {e}")
        return False
