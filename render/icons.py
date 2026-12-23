# -*- coding: utf-8 -*-
import os

from render.composer import (
    CharSpec, compose_full,
    get_icon_mask, default_icon_font_size,
)
from render.export import save_image


def render_icons(icon_paths, settings, progress_callback=None):
    """
    У каждой иконки — СВОЙ холст под её пропорции. Общий холст дал бы
    кривые отступы для иконок разной формы (широкое облако vs узкая
    капля дождя). geom здесь НЕ передаётся — compose_full посчитает
    его локально по одной иконке.
    """
    used_filenames = set()
    total = len(icon_paths)
    generated = []

    for index, icon_path in enumerate(icon_paths, 1):
        icon_name = os.path.splitext(os.path.basename(icon_path))[0]
        spec = CharSpec(icon_path=icon_path, index=index)
        img = compose_full(spec, settings)
        out_path = save_image(img, settings, index, icon_name, used_filenames)
        generated.append(out_path)
        if progress_callback:
            progress_callback(index, total)

    return generated
