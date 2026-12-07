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
Codificação segura de imagens em Data URI base64 com controle de teto em megapixels
para inferência multimodal local (VLM).

AuditPDF - Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
"""
from __future__ import annotations

import base64
import io
import math
from typing import Union

import numpy as np
from PIL import Image, ImageOps


def encode_image_to_data_uri(
    image_input: Union[bytes, np.ndarray, Image.Image],
    max_megapixels: float = 1.0,
) -> tuple[str, int, int]:
    """
    Codifica imagem para Data URI base64 no formato data:image/png;base64,...

    Aceita bytes (PNG/JPEG), numpy.ndarray (RGB ou monocromático) ou PIL.Image.Image.
    Redimensiona proporcionalmente mantendo o aspect ratio se width * height
    ultrapassar max_megapixels * 1.000.000, reduzindo o consumo de tokens visuais.

    Retorna:
        Tuple[str, int, int]: (data_uri, orig_width, orig_height)
        onde orig_width e orig_height são as dimensões originais da imagem de entrada.
    """
    if not math.isfinite(float(max_megapixels)) or float(max_megapixels) <= 0.0:
        raise ValueError(f"max_megapixels inválido: {max_megapixels}")

    max_input_pixels = 50_000_000
    if Image.MAX_IMAGE_PIXELS is None or Image.MAX_IMAGE_PIXELS > max_input_pixels:
        Image.MAX_IMAGE_PIXELS = max_input_pixels

    def _to_rgb_white_bg(im: Image.Image) -> Image.Image:
        if im.mode in ("RGBA", "LA", "PA") or (
            im.mode == "P" and "transparency" in im.info
        ):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            return bg
        return im if im.mode == "RGB" else im.convert("RGB")

    if isinstance(image_input, bytes):
        if not image_input:
            raise ValueError("Imagem em bytes vazia.")
        with Image.open(io.BytesIO(image_input)) as opened:
            w_chk, h_chk = opened.size
            if (w_chk * h_chk) > max_input_pixels:
                raise ValueError(f"Imagem excede limite seguro de 50 MPx: {w_chk}x{h_chk}")
            opened.load()
            pil_img = _to_rgb_white_bg(ImageOps.exif_transpose(opened))
    elif isinstance(image_input, np.ndarray):
        if image_input.size == 0:
            raise ValueError("Matriz de imagem vazia.")
        if image_input.ndim < 2 or (int(image_input.shape[0]) * int(image_input.shape[1])) > max_input_pixels:
            raise ValueError(f"Matriz de imagem excede limite seguro de 50 MPx ou dimensão inválida: {image_input.shape}")
        arr = image_input
        if arr.dtype != np.uint8:
            arr = np.clip(arr, 0, 255).astype(np.uint8)
        if arr.ndim == 3 and arr.shape[2] == 1:
            arr = arr[:, :, 0]
        if arr.ndim == 2:
            pil_img = Image.fromarray(arr).convert("RGB")
        elif arr.ndim == 3 and arr.shape[2] in (3, 4):
            pil_img = _to_rgb_white_bg(Image.fromarray(arr))
        else:
            raise ValueError(f"Dimensão de matriz de imagem não suportada: {image_input.shape}")
    elif isinstance(image_input, Image.Image):
        w_chk, h_chk = image_input.size
        if (w_chk * h_chk) > max_input_pixels:
            raise ValueError(f"Imagem PIL excede limite seguro de 50 MPx: {w_chk}x{h_chk}")
        pil_img = _to_rgb_white_bg(image_input)
    else:
        raise TypeError(f"Tipo de entrada não suportado para imagem: {type(image_input)}")

    orig_width, orig_height = pil_img.size

    # Controle de resolução e tokens de visão via redimensionamento LANCZOS
    total_pixels = orig_width * orig_height
    max_pixels = max(1, int(float(max_megapixels) * 1_000_000))
    if total_pixels > max_pixels and total_pixels > 0:
        scale = (max_pixels / float(total_pixels)) ** 0.5
        new_w = max(1, int(round(orig_width * scale)))
        new_h = max(1, int(round(orig_height * scale)))
        pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    b64_str = base64.b64encode(buf.getvalue()).decode("utf-8")
    data_uri = f"data:image/png;base64,{b64_str}"
    return data_uri, orig_width, orig_height
