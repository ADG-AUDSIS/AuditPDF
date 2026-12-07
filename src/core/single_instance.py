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
Mecanismo de Instância Única e IPC Local para o AuditPDF.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
Garante que apenas uma instância do AuditPDF execute simultaneamente (RNF01 / RNF04).
"""
import getpass
import hashlib
import logging
import sys
import time
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QCoreApplication, QLockFile, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from src.config.constants import DATA_DIR

logger = logging.getLogger("AuditPDF.SingleInstance")

def _build_default_server_name() -> str:
    try:
        user_id = getpass.getuser()
    except Exception:
        user_id = "user"
    scope = f"{user_id}|{DATA_DIR.resolve()}"
    digest = hashlib.sha256(scope.encode("utf-8", errors="ignore")).hexdigest()[:12]
    return f"AuditPDF_IPC_{digest}"

DEFAULT_SERVER_NAME = _build_default_server_name()
MAX_IPC_PAYLOAD_BYTES = 16 * 1024
IPC_READ_TIMEOUT_MS = 2000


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
            lock_err = self.lock.error()
            if lock_err == QLockFile.LockError.LockFailedError:
                # Outra instância está executando: conecta via IPC para notificá-la
                self._notify_running_instance()
                return False
            logger.error(
                "Erro ao adquirir arquivo de lock '%s' (código=%s); operando sem trava exclusiva e sem derrubar servidor IPC ativo.",
                self.lock_file_path,
                lock_err,
            )
            return True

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
        connected = False
        socket = QLocalSocket()
        for attempt in range(5):
            socket.connectToServer(self.server_name)
            if socket.waitForConnected(200):
                connected = True
                break
            socket.abort()
            if attempt < 4:
                time.sleep(0.05)

        if connected:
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
        """Inicia o QLocalServer para escutar novas conexões restritas ao usuário atual."""
        self.server = QLocalServer()
        try:
            self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        except Exception as exc_opt:
            logger.warning(f"Não foi possível restringir socket IPC ao usuário atual: {exc_opt}")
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
        """Lida com todas as conexões pendentes de novas instâncias."""
        if self.server is None:
            return
        while self.server.hasPendingConnections():
            client_socket = self.server.nextPendingConnection()
            if client_socket:
                self._handle_pending_connection(client_socket)

    def _handle_pending_connection(self, client_socket: QLocalSocket) -> None:
        """Lê payload completo delimitado por newline/disconnect com limite de tamanho e timeout."""
        if self.server is None:
            return
        client_socket.setParent(self.server)
        buffer = bytearray()
        is_done = False
        oversized = False
        idle_timer = QTimer(client_socket)
        idle_timer.setSingleShot(True)

        def _cleanup():
            nonlocal is_done
            if is_done:
                return
            is_done = True
            idle_timer.stop()
            msg = ""
            if not oversized:
                raw_line = bytes(buffer).split(b"\n", 1)[0]
                msg = raw_line.decode("utf-8", errors="replace").strip()
            else:
                logger.warning("Payload IPC acima de %d bytes descartado por segurança.", MAX_IPC_PAYLOAD_BYTES)
            try:
                client_socket.readyRead.disconnect()
            except Exception:
                pass
            try:
                client_socket.disconnected.disconnect()
            except Exception:
                pass
            try:
                client_socket.disconnectFromServer()
            except Exception:
                pass
            client_socket.deleteLater()
            if msg:
                logger.info(f"Mensagem recebida de outra instância via IPC: {msg}")
                if self.on_message_callback:
                    try:
                        self.on_message_callback(msg)
                    except Exception as e:
                        logger.exception(f"Erro no callback de IPC da instância única: {e}")

        def _read_data():
            nonlocal oversized
            if is_done:
                return
            try:
                # Lê até MAX_IPC_PAYLOAD_BYTES + 1 para detectar estouro sem alocar memória ilimitada
                remaining = (MAX_IPC_PAYLOAD_BYTES + 1) - len(buffer)
                if remaining > 0 and client_socket.bytesAvailable() > 0:
                    chunk = bytes(client_socket.read(remaining))
                    if chunk:
                        buffer.extend(chunk)
                if len(buffer) > MAX_IPC_PAYLOAD_BYTES and b"\n" not in buffer[:MAX_IPC_PAYLOAD_BYTES]:
                    oversized = True
            except Exception:
                pass

        def _on_ready_read():
            _read_data()
            if oversized or b"\n" in buffer or len(buffer) >= MAX_IPC_PAYLOAD_BYTES:
                _cleanup()

        def _on_disconnected():
            _read_data()
            _cleanup()

        idle_timer.timeout.connect(_cleanup)
        idle_timer.start(IPC_READ_TIMEOUT_MS)
        client_socket.readyRead.connect(_on_ready_read)
        client_socket.disconnected.connect(_on_disconnected)

        if client_socket.bytesAvailable() > 0:
            _on_ready_read()

    def _extract_payload_from_argv(self) -> str:
        """Identifica argumento de arquivo suportado passado na linha de comando ou retorna 'ACTIVATE'."""
        from src.config.constants import is_image_file

        supported_exts = (".pdf", ".md", ".markdown")
        for arg in sys.argv[1:]:
            if not arg.startswith("-"):
                cand = Path(arg)
                if cand.is_file() and (cand.suffix.lower() in supported_exts or is_image_file(cand)):
                    raw = str(cand.resolve())
                    return raw.replace("\r", "").replace("\n", "")
                if arg.lower().endswith(".pdf"):
                    return arg.replace("\r", "").replace("\n", "")
        return "ACTIVATE"

    def __del__(self):
        try:
            if QCoreApplication.instance() is not None:
                self.release()
        except Exception:
            pass
