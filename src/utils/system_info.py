"""
Inspeção de recursos locais de hardware e diagnóstico de conformidade.
AuditPDF - CGM-Rio.
"""
import os
import psutil
from typing import Dict, Any

def get_system_hardware_info() -> Dict[str, Any]:
    """Retorna métricas da máquina local sem realizar conexões de rede."""
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.getcwd())
    
    return {
        "cpu_count_logical": psutil.cpu_count(logical=True) or 4,
        "cpu_count_physical": psutil.cpu_count(logical=False) or 2,
        "ram_total_mb": round(mem.total / (1024 * 1024), 1),
        "ram_available_mb": round(mem.available / (1024 * 1024), 1),
        "ram_percent_used": mem.percent,
        "disk_free_gb": round(disk.free / (1024 * 1024 * 1024), 2),
        "is_ram_adequate": mem.available >= (1500 * 1024 * 1024),
    }

def get_current_process_memory_mb() -> float:
    """Retorna o consumo RSS de memória RAM do processo atual do AuditPDF."""
    process = psutil.Process(os.getpid())
    return round(process.memory_info().rss / (1024 * 1024), 1)
