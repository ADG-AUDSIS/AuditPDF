"""
Módulo de Provedores de Inteligência Artificial do AuditPDF.
Arquitetura desacoplada para IA Local (Offline) e Provedores de API Externa.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from src.engines.providers.base import BaseAIProvider
from src.engines.providers.local_provider import LocalAIProvider
from src.engines.providers.api_provider import ExternalAPIProvider

__all__ = ["BaseAIProvider", "LocalAIProvider", "ExternalAPIProvider"]
