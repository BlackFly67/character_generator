# -*- coding: utf-8 -*-
from render.composer import (
    CharSpec, compose_full, compute_batch_geometry,
)
from render.export import save_image


def render_characters(characters, settings, progress_callback=None):
    if settings.icon_mode:
        from render.icons import render_icons
        return render_icons(characters, settings, progress_callback)
    return render_text_characters(characters, settings, progress_callback)


def render_text_characters(characters, settings, progress_callback=None):
    used_filenames = set()
    generated = []
    total = len(characters)

    # ОБЩИЙ ХОЛСТ ДЛЯ ВСЕГО БАТЧА: считаем один раз по максимальным
    # метрикам всех символов — узкая буква центрируется в слоте
    # широкой, базовая линия общая.
    specs = [CharSpec(text=ch, index=i) for i, ch in enumerate(characters, 1)]
    batch_geom = compute_batch_geometry(specs, settings)

    for spec in specs:
        img = compose_full(spec, settings, geom=batch_geom)
        out_path = save_image(img, settings, spec.index, spec.text, used_filenames)
        generated.append(out_path)
        if progress_callback:
            progress_callback(spec.index, total)

    return generated


def render_arc_characters(characters, settings, progress_callback=None):
    old = settings.arc_text_enabled
    settings.arc_text_enabled = True
    try:
        return render_text_characters(characters, settings, progress_callback)
    finally:
        settings.arc_text_enabled = old
