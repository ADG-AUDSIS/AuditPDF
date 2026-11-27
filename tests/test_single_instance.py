"""
Testes unitários automatizados para o SingleInstanceGuard.
Verifica aquisição de lock, detecção de instâncias secundárias e comunicação IPC.
"""
from PySide6.QtWidgets import QApplication

from src.core.single_instance import SingleInstanceGuard, MAX_IPC_PAYLOAD_BYTES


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
        if len(received_messages) > 1:
            assert len(received_messages[-1].encode("utf-8")) <= MAX_IPC_PAYLOAD_BYTES
    finally:
        guard1.release()
