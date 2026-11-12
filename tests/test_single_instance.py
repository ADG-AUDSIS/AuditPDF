"""
Testes unitários automatizados para o SingleInstanceGuard.
Verifica aquisição de lock, detecção de instâncias secundárias e comunicação IPC.
"""
import pytest
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from src.core.single_instance import SingleInstanceGuard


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
    lock_file = tmp_path / "test_app_ipc.lock"
    server_name = "AuditPDF_Test_Server_IPC"
    received_messages = []

    def on_message(msg: str):
        received_messages.append(msg)

    guard1 = SingleInstanceGuard(lock_file_path=lock_file, server_name=server_name)
    assert guard1.try_acquire(on_another_instance_message=on_message) is True

    # Simula cliente enviando mensagem para a instância ativa
    from PySide6.QtNetwork import QLocalSocket
    client = QLocalSocket()
    client.connectToServer(server_name)
    assert client.waitForConnected(1000) is True
    client.write(b"TEST_PROCESS.pdf\n")
    client.flush()
    client.waitForBytesWritten(1000)

    # Processa nova conexão no servidor
    if guard1.server and guard1.server.waitForNewConnection(1000):
        client_sock = guard1.server.nextPendingConnection()
        if client_sock:
            client_sock.waitForReadyRead(1000)
            data = bytes(client_sock.readAll()).decode("utf-8").strip()
            if guard1.on_message_callback:
                guard1.on_message_callback(data)

    client.disconnectFromServer()
    client.waitForDisconnected(500)

    for _ in range(5):
        QApplication.processEvents()

    assert len(received_messages) >= 1
    assert "TEST_PROCESS.pdf" in received_messages[0]
    guard1.release()
