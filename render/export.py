# -*- coding: utf-8 -*-
"""Общий экспорт символов и иконок в PNG и RLE."""

import os
from pathlib import Path

from rle_tool import png_to_rle
from utils import format_filename


OUTPUT_DIR = Path("output")
RLE_DIR = OUTPUT_DIR / "rle"


def save_rle(img, filename):
    """Автовыбор формата без потерь, включая BGRA при палитре свыше 256 цветов."""
    Path(filename).write_bytes(png_to_rle(img))


def output_basename(settings, index, name, size, used_filenames):
    """Общее имя для превью, PNG и RLE с учётом повторов в текущем наборе."""
    base_name = format_filename(
        settings.filename_template, settings.font_size, index, name,
        font_path=settings.font_path, size=size,
    )
    if settings.cutout_mode and not settings.transparent_text and not settings.transparent_background:
        base_name += "_cutout"

    final_name = base_name
    n = 2
    while os.path.normcase(final_name) in used_filenames:
        final_name = f"{base_name}_{n}"
        n += 1
    used_filenames.add(os.path.normcase(final_name))
    return final_name


def preview_basename(settings, specs, size):
    """Считаем суффикс повтора без повторного рендера предыдущих изображений."""
    used = set()
    template = settings.filename_template or ""
    uses_size = any(key in template for key in ("{width", "{height", "{size"))
    if not specs:
        return ""
    for spec in specs:
        item_size = size
        name = spec.text
        if spec.icon_path is not None:
            name = Path(spec.icon_path).stem
            if uses_size and spec is not specs[-1]:
                # У символов холст общий, у каждой иконки свой.
                from render.composer import compute_batch_geometry
                geom = compute_batch_geometry([spec], settings)
                item_size = geom.canvas_w, geom.canvas_h
        result = output_basename(settings, spec.index, name, item_size, used)
    return result


def save_image(img, settings, index, name, used_filenames):
    """Сохраняет оба формата с общим именем и возвращает путь к PNG."""
    final_name = output_basename(settings, index, name, img.size, used_filenames)
    OUTPUT_DIR.mkdir(exist_ok=True)
    png_path = OUTPUT_DIR / f"{final_name}.png"
    img.save(png_path, "PNG")
    if settings.create_rle:
        RLE_DIR.mkdir(exist_ok=True)
        save_rle(img, RLE_DIR / f"{final_name}.rle")
    return str(png_path)
