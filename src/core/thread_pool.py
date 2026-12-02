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
Gerenciador centralizado e thread-safe de QThreadPool.
AuditPDF - CGM-Rio.
"""
import threading

import psutil
from PySide6.QtCore import QThreadPool


class CentralThreadPool:
    """Singleton do pool de threads assíncrono do Qt."""
    _instance = None
    _lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> QThreadPool:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    pool = QThreadPool()
                    # Aloca número seguro de threads baseado nos núcleos físicos para evitar thrashing de CPU
                    cores = psutil.cpu_count(logical=False) or 4
                    pool.setMaxThreadCount(max(2, cores))
                    cls._instance = pool
        return cls._instance
