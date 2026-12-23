# -*- coding: utf-8 -*-
"""Общий экспорт символов и иконок в PNG и RLE."""

from pathlib import Path

from rle_tool import png_to_rle
from utils import format_filename


OUTPUT_DIR = Path("output")
RLE_DIR = OUTPUT_DIR / "rle"


def save_rle(img, filename):
    """Автовыбор формата без потерь, включая BGRA при палитре свыше 256 цветов."""
    Path(filename).write_bytes(png_to_rle(img))


def save_image(img, settings, index, name, used_filenames):
    """Сохраняет оба формата с общим именем и возвращает путь к PNG."""
    base_name = format_filename(settings.filename_template, settings.font_size, index, name)
    if settings.cutout_mode and not settings.transparent_text and not settings.transparent_background:
        base_name += "_cutout"

    final_name = base_name
    n = 2
    while final_name in used_filenames:
        final_name = f"{base_name}_{n}"
        n += 1
    used_filenames.add(final_name)

    OUTPUT_DIR.mkdir(exist_ok=True)
    png_path = OUTPUT_DIR / f"{final_name}.png"
    img.save(png_path, "PNG")
    if settings.create_rle:
        RLE_DIR.mkdir(exist_ok=True)
        save_rle(img, RLE_DIR / f"{final_name}.rle")
    return str(png_path)
