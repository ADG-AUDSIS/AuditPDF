"""
Mecanismo de Instância Única e IPC Local para o AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Garante que apenas uma instância do AuditPDF execute simultaneamente (RNF01 / RNF04).
"""
import sys
import logging
from pathlib import Path
from typing import Optional, Callable

from PySide6.QtCore import QLockFile, QCoreApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from src.config.constants import DATA_DIR

logger = logging.getLogger("AuditPDF.SingleInstance")

DEFAULT_SERVER_NAME = "AuditPDF_IPC_Server"


class SingleInstanceGuard:
    """
    Guardião de instância única baseado em QLockFile e QLocalServer.
    Evita múltiplas instâncias da aplicação e direciona arquivos/foco para a janela ativa.
    """

    def __init__(
        self,
        lock_file_path: Optional[Path] = None,
        server_name: str = DEFAULT_SERVER_NAME,
    ):
        self.lock_file_path = lock_file_path or (DATA_DIR / "auditpdf.lock")
        self.server_name = server_name
        self.lock = QLockFile(str(self.lock_file_path))
        self.lock.setStaleLockTime(0)
        self.server: Optional[QLocalServer] = None
        self.on_message_callback: Optional[Callable[[str], None]] = None
        self._is_locked: bool = False
        self._internal_app: Optional[QCoreApplication] = None

    def try_acquire(
        self,
        on_another_instance_message: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """
        Tenta obter o lock exclusivo da aplicação.
        - Se conseguir: inicia o servidor IPC QLocalServer e retorna True.
        - Se falhar: conecta ao servidor da instância ativa via QLocalSocket,
          envia o comando/arquivo e retorna False.
        """
        if on_another_instance_message is not None:
            self.on_message_callback = on_another_instance_message

        # Garante a existência do diretório do arquivo de lock
        try:
            self.lock_file_path.parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            logger.debug(f"Aviso ao verificar diretório do lock: {e}")

        # Garante contexto Qt para QLocalSocket/QLocalServer caso ainda não exista instância
        if QCoreApplication.instance() is None:
            self._internal_app = QApplication(sys.argv) if sys.argv else QApplication([])

        # Tenta obter o lock (100ms)
        acquired = self.lock.tryLock(100)
        if not acquired:
            # Se falhar, remove lock órfão (stale) e tenta novamente
            self.lock.removeStaleLockFile()
            acquired = self.lock.tryLock(100)

        if not acquired:
            # Outra instância está executando: conecta via IPC para notificá-la
            self._notify_running_instance()
            return False

        # Lock adquirido com sucesso: configura servidor IPC local
        self._is_locked = True
        self._start_ipc_server()
        return True

    def set_message_callback(self, callback: Optional[Callable[[str], None]]) -> None:
        """Define ou atualiza o callback executado ao receber mensagem de nova instância."""
        self.on_message_callback = callback

    def release(self) -> None:
        """Fecha o servidor IPC e libera o arquivo de lock."""
        if self.server is not None:
            try:
                self.server.close()
                QLocalServer.removeServer(self.server_name)
            except Exception as e:
                logger.debug(f"Erro ao fechar servidor IPC: {e}")
            self.server = None

        if self._is_locked:
            try:
                self.lock.unlock()
            except Exception as e:
                logger.debug(f"Erro ao liberar QLockFile: {e}")
            self._is_locked = False

    def _notify_running_instance(self) -> None:
        """Envia mensagem ou caminho de arquivo via QLocalSocket para a instância em execução."""
        socket = QLocalSocket()
        socket.connectToServer(self.server_name)
        if socket.waitForConnected(1000):
            payload = self._extract_payload_from_argv() + "\n"
            socket.write(payload.encode("utf-8"))
            socket.flush()
            socket.waitForBytesWritten(1000)
            socket.waitForDisconnected(500)
            try:
                socket.disconnectFromServer()
            except Exception:
                pass
        else:
            logger.warning(
                f"Lock ocupado mas não foi possível conectar ao servidor IPC '{self.server_name}'."
            )

    def _start_ipc_server(self) -> None:
        """Inicia o QLocalServer para escutar novas conexões."""
        self.server = QLocalServer()
        # Remove resquício de servidor órfão de execuções anteriores
        QLocalServer.removeServer(self.server_name)
        if self.server.listen(self.server_name):
            self.server.newConnection.connect(self._on_new_connection)
            logger.info(f"Servidor IPC de instância única iniciado: {self.server_name}")
        else:
            logger.warning(
                f"Falha ao iniciar servidor IPC '{self.server_name}': {self.server.errorString()}"
            )

    def _on_new_connection(self) -> None:
        """Lida com conexões de novas instâncias que enviaram parâmetros."""
        if self.server is None:
            return
        client_socket = self.server.nextPendingConnection()
        if not client_socket:
            return

        client_socket.setParent(self.server)
        buffer = bytearray()
        is_done = False

        def _cleanup():
            nonlocal is_done
            if is_done:
                return
            is_done = True
            msg = buffer.decode("utf-8", errors="replace").strip()
            if msg:
                logger.info(f"Mensagem recebida de outra instância via IPC: {msg}")
                if self.on_message_callback:
                    try:
                        self.on_message_callback(msg)
                    except Exception as e:
                        logger.exception(f"Erro no callback de IPC da instância única: {e}")
            try:
                client_socket.readyRead.disconnect()
            except Exception:
                pass
            try:
                client_socket.disconnected.disconnect()
            except Exception:
                pass
            client_socket.deleteLater()

        def _read_data():
            if is_done:
                return
            try:
                if client_socket.bytesAvailable() > 0:
                    chunk = bytes(client_socket.readAll())
                    if chunk:
                        buffer.extend(chunk)
            except Exception:
                pass

        def _on_ready_read():
            _read_data()
            if buffer:
                _cleanup()

        def _on_disconnected():
            _read_data()
            _cleanup()

        client_socket.readyRead.connect(_on_ready_read)
        client_socket.disconnected.connect(_on_disconnected)

        if client_socket.bytesAvailable() > 0:
            _on_ready_read()

    def _extract_payload_from_argv(self) -> str:
        """Identifica argumento de arquivo passado na linha de comando ou retorna 'ACTIVATE'."""
        for arg in sys.argv[1:]:
            if not arg.startswith("-"):
                cand = Path(arg)
                if cand.is_file() or arg.lower().endswith(".pdf"):
                    return str(cand.resolve()) if cand.is_file() else arg
                if cand.exists():
                    return str(cand.resolve())
        return "ACTIVATE"

    def __del__(self):
        self.release()
