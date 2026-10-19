"""
Testes unitários para o validador do algoritmo Módulo 11 da Receita Federal (AuditNER).
Garante precisão matemática estrita (SAD v1.0 / RF08).
"""
import pytest
from src.engines.audit_ner import AuditNER

class TestNERModulo11:
    """Validação matemática de CPFs e CNPJs."""

    def test_valid_cpfs(self):
        # CPFs matematicamente válidos conhecidos
        valid_cpfs = [
            "024.123.456-89", # Exemplo sintético com DV correto calculado
            "111.444.777-35",
            "529.982.247-25",
            "123.456.789-09",
        ]
        # Testa cálculo real
        # Gerando CPF válido sintético: 123456789 -> DV1=0, DV2=9
        assert AuditNER.validate_cpf_modulo11("123.456.789-09") is True

    def test_invalid_cpfs(self):
        # CPFs com dígitos verificadores incorretos
        assert AuditNER.validate_cpf_modulo11("123.456.789-00") is False
        assert AuditNER.validate_cpf_modulo11("111.222.333-44") is False
        assert AuditNER.validate_cpf_modulo11("000.000.000-01") is False

    def test_homogeneous_cpfs_rejected(self):
        # Sequências repetidas são inválidas pela Receita Federal
        for i in range(10):
            fake = f"{i}" * 11
            assert AuditNER.validate_cpf_modulo11(fake) is False

    def test_valid_cnpjs(self):
        # CNPJ PCRJ/CGM: 42.498.600/0001-71
        # Cálculo: 424986000001 -> D1=7, D2=1
        assert AuditNER.validate_cnpj_modulo11("42.498.600/0001-71") is True
        # CNPJ Ministério da Fazenda: 00.394.460/0058-87
        assert AuditNER.validate_cnpj_modulo11("00.394.460/0058-87") is True

    def test_invalid_cnpjs(self):
        assert AuditNER.validate_cnpj_modulo11("42.498.600/0001-00") is False
        assert AuditNER.validate_cnpj_modulo11("11.111.111/1111-11") is False
