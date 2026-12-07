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
Testes unitários automatizados para o SingleInstanceGuard.
Verifica aquisição de lock, detecção de instâncias secundárias e comunicação IPC.
"""
from PySide6.QtWidgets import QApplication

from src.core.single_instance import MAX_IPC_PAYLOAD_BYTES, SingleInstanceGuard


def test_single_instance_acquire_and_release(tmp_path, qapp):
    lock_file = tmp_path / "test_app.lock"
    server_name = "AuditPDF_Test_Server_1"

    guard1 = SingleInstanceGuard(lock_file_path=lock_file, server_name=server_name)
    assert guard1.try_acquire() is True

    # Segunda tentativa na mesma lock deve falhar
    guard2 = SingleInstanceGuard(lock_file_path=lock_file, server_name=server_name)
    assert guard2.try_acquire() is False

    # Após liberar a primeira, a segunda deve conseguir adquirir
    guard1.release()
    guard3 = SingleInstanceGuard(lock_file_path=lock_file, server_name=server_name)
    assert guard3.try_acquire() is True
    guard3.release()


def test_single_instance_ipc_message(tmp_path, qapp):
    import time

    from PySide6.QtNetwork import QLocalSocket

    lock_file = tmp_path / "test_app_ipc.lock"
    server_name = "AuditPDF_Test_Server_IPC"
    received_messages = []

    def on_message(msg: str):
        received_messages.append(msg)

    guard1 = SingleInstanceGuard(lock_file_path=lock_file, server_name=server_name)
    assert guard1.try_acquire(on_another_instance_message=on_message) is True
    try:
        # 1. Envia mensagem fragmentada pelo caminho real de sinais do servidor IPC
        client = QLocalSocket()
        client.connectToServer(guard1.server_name)
        assert client.waitForConnected(1000) is True
        client.write(b"TEST_")
        client.flush()
        QApplication.processEvents()
        client.write(b"PROCESS.pdf\n")
        client.flush()
        client.waitForBytesWritten(1000)

        t0 = time.monotonic()
        while not received_messages and (time.monotonic() - t0 < 2.0):
            QApplication.processEvents()
            time.sleep(0.01)

        client.disconnectFromServer()
        client.waitForDisconnected(500)
        assert len(received_messages) == 1
        assert received_messages[0] == "TEST_PROCESS.pdf"

        # 2. Envia payload acima de MAX_IPC_PAYLOAD_BYTES e valida que é limitado/rejeitado sem DoS
        client2 = QLocalSocket()
        client2.connectToServer(guard1.server_name)
        assert client2.waitForConnected(1000) is True
        client2.write(b"X" * 32768 + b"\n")
        client2.flush()
        client2.waitForBytesWritten(1000)
        for _ in range(15):
            QApplication.processEvents()
            time.sleep(0.01)
        client2.disconnectFromServer()
        assert len(received_messages) == 1
        assert all(len(m.encode("utf-8")) <= MAX_IPC_PAYLOAD_BYTES for m in received_messages)
    finally:
        guard1.release()
