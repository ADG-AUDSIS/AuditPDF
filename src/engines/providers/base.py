"""
Contrato Base Abstrato para Provedores de IA no AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Tuple


class BaseAIProvider(ABC):
    """Contrato base para inferência multimodal e transcrição assistida."""

    @property
    @abstractmethod
    def is_local(self) -> bool:
        """Indica se o provedor opera 100% offline no hardware local."""
        pass

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Nome amigável do provedor para telemetria e avisos de tela."""
        pass

    @abstractmethod
    def transcribe_page(
        self,
        image_bytes: bytes,
        prompt: str = "",
        rules_prompt: str = "",
        thinking_mode: Optional[bool] = None,
        lang: str = "por",
    ) -> str:
        """Executa a transcrição estruturada de uma página a partir de seus bytes de imagem."""
        pass

    @abstractmethod
    def locate_regions(self, image_bytes: bytes) -> List[Dict[str, Any]]:
        """Mapeia regiões de interesse (manuscritos, carimbos, tabelas) na imagem."""
        pass

    @abstractmethod
    def test_connection(self) -> Tuple[bool, str]:
        """Testa conectividade e credenciais do provedor."""
        pass
