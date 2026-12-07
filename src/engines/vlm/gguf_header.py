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
Leitor leve de cabeçalho binário GGUF (v2/v3) para inspeção de metadados sem carregar pesos.
Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
import os
import struct
from pathlib import Path
from typing import Any, Optional, Union

_GGUF_TYPE_UINT8 = 0
_GGUF_TYPE_INT8 = 1
_GGUF_TYPE_UINT16 = 2
_GGUF_TYPE_INT16 = 3
_GGUF_TYPE_UINT32 = 4
_GGUF_TYPE_INT32 = 5
_GGUF_TYPE_FLOAT32 = 6
_GGUF_TYPE_BOOL = 7
_GGUF_TYPE_STRING = 8
_GGUF_TYPE_ARRAY = 9
_GGUF_TYPE_UINT64 = 10
_GGUF_TYPE_INT64 = 11
_GGUF_TYPE_FLOAT64 = 12

_GGUF_SCALAR_SIZES: dict[int, int] = {
    _GGUF_TYPE_UINT8: 1,
    _GGUF_TYPE_INT8: 1,
    _GGUF_TYPE_BOOL: 1,
    _GGUF_TYPE_UINT16: 2,
    _GGUF_TYPE_INT16: 2,
    _GGUF_TYPE_UINT32: 4,
    _GGUF_TYPE_INT32: 4,
    _GGUF_TYPE_FLOAT32: 4,
    _GGUF_TYPE_UINT64: 8,
    _GGUF_TYPE_INT64: 8,
    _GGUF_TYPE_FLOAT64: 8,
}


_MAX_GGUF_SKIP_DEPTH = 8
_MAX_GGUF_ARRAY_ITEMS = 250_000


def _skip_gguf_value(fh: Any, val_type: int, file_size: int = 0, _depth: int = 0) -> bool:
    """Avança o cursor do arquivo sobre um valor GGUF de tipo arbitrário sem alocá-lo em memória."""
    if _depth > _MAX_GGUF_SKIP_DEPTH:
        return False
    scalar_sz = _GGUF_SCALAR_SIZES.get(val_type)
    if scalar_sz is not None:
        if file_size > 0 and fh.tell() + scalar_sz > file_size:
            return False
        fh.seek(scalar_sz, os.SEEK_CUR)
        return True
    if val_type == _GGUF_TYPE_STRING:
        raw_len = fh.read(8)
        if len(raw_len) < 8:
            return False
        str_len = struct.unpack("<Q", raw_len)[0]
        if file_size > 0 and fh.tell() + str_len > file_size:
            return False
        fh.seek(str_len, os.SEEK_CUR)
        return True
    if val_type == _GGUF_TYPE_ARRAY:
        raw_hdr = fh.read(12)
        if len(raw_hdr) < 12:
            return False
        elem_type, arr_len = struct.unpack("<IQ", raw_hdr)
        elem_scalar_sz = _GGUF_SCALAR_SIZES.get(elem_type)
        if elem_scalar_sz is not None:
            skip_bytes = elem_scalar_sz * arr_len
            if file_size > 0 and fh.tell() + skip_bytes > file_size:
                return False
            fh.seek(skip_bytes, os.SEEK_CUR)
            return True
        if arr_len > _MAX_GGUF_ARRAY_ITEMS:
            return False
        return all(_skip_gguf_value(fh, elem_type, file_size=file_size, _depth=_depth + 1) for _ in range(arr_len))
    return False


def _read_gguf_int_value(fh: Any, val_type: int) -> Optional[int]:
    """Lê um inteiro positivo de metadado GGUF (u32, i32, u64 ou i64)."""
    if val_type == _GGUF_TYPE_UINT32:
        raw = fh.read(4)
        return struct.unpack("<I", raw)[0] if len(raw) == 4 else None
    if val_type == _GGUF_TYPE_INT32:
        raw = fh.read(4)
        return struct.unpack("<i", raw)[0] if len(raw) == 4 else None
    if val_type == _GGUF_TYPE_UINT64:
        raw = fh.read(8)
        return struct.unpack("<Q", raw)[0] if len(raw) == 8 else None
    if val_type == _GGUF_TYPE_INT64:
        raw = fh.read(8)
        return struct.unpack("<q", raw)[0] if len(raw) == 8 else None
    return None


def read_gguf_layer_count(model_path: Union[str, Path]) -> Optional[int]:
    """
    Lê a quantidade de camadas/blocos (<arch>.block_count) diretamente do cabeçalho
    binário de qualquer arquivo GGUF (v2/v3) percorrendo a tabela KV com seek O(1)
    sobre arrays/strings longos, sem carregar pesos na memória.
    """
    try:
        path = Path(model_path)
        file_size = path.stat().st_size if path.is_file() else 0
        if file_size < 24:
            return None

        # 1. Parsing estrutural conforme especificação GGUF v2/v3
        with open(path, "rb") as f:
            hdr = f.read(24)
            if len(hdr) < 24 or hdr[:4] != b"GGUF":
                return None
            version, _tensor_count, kv_count = struct.unpack("<IQQ", hdr[4:24])
            if version in (2, 3) and 1 <= kv_count <= 4096:
                parsed_ok = True
                for _ in range(kv_count):
                    raw_klen = f.read(8)
                    if len(raw_klen) < 8:
                        parsed_ok = False
                        break
                    klen = struct.unpack("<Q", raw_klen)[0]
                    if klen == 0 or klen > 512:
                        parsed_ok = False
                        break
                    key_bytes = f.read(klen)
                    if len(key_bytes) < klen:
                        parsed_ok = False
                        break
                    raw_vtype = f.read(4)
                    if len(raw_vtype) < 4:
                        parsed_ok = False
                        break
                    vtype = struct.unpack("<I", raw_vtype)[0]
                    if key_bytes.endswith(b".block_count"):
                        is_aux_modality = (b".vision." in key_bytes) or (b".audio." in key_bytes)
                        if not is_aux_modality and vtype in (
                            _GGUF_TYPE_UINT32,
                            _GGUF_TYPE_INT32,
                            _GGUF_TYPE_UINT64,
                            _GGUF_TYPE_INT64,
                        ):
                            val = _read_gguf_int_value(f, vtype)
                            if val is not None and 1 <= val <= 512:
                                return int(val)
                            continue
                    if not _skip_gguf_value(f, vtype, file_size=file_size):
                        parsed_ok = False
                        break
                if parsed_ok:
                    return None

        # 2. Fallback tolerante para cabeçalhos parciais/compactos (ex.: fixtures sintéticos), ignorando .vision./.audio.
        with open(path, "rb") as f:
            head = f.read(min(file_size, 131072))
        marker = b".block_count"
        search_from = 0
        while True:
            idx = head.find(marker, search_from)
            if idx == -1:
                return None
            search_from = idx + len(marker)
            prefix_ctx = head[max(0, idx - 32) : idx]
            if b".vision" in prefix_ctx or b".audio" in prefix_ctx:
                continue
            pos = idx + len(marker)
            if pos + 8 > len(head):
                return None
            val_type, val = struct.unpack_from("<II", head, pos)
            if val_type in (_GGUF_TYPE_UINT32, _GGUF_TYPE_INT32) and 1 <= val <= 512:
                return int(val)
            if val_type in (_GGUF_TYPE_UINT64, _GGUF_TYPE_INT64) and pos + 12 <= len(head):
                val64 = struct.unpack_from("<Q", head, pos + 4)[0]
                if 1 <= val64 <= 512:
                    return int(val64)
        return None
    except Exception:
        return None
