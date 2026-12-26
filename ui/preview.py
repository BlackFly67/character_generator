# -*- coding: utf-8 -*-
"""
Панель предпросмотра.
- Единый compose_full из render.composer.
- Общий холст для батча текста/дуги.
- У иконок — свой холст на каждую.
- Зум, скролл колесом, панорама зажатой ЛКМ.
- Debounce рендера (40 мс).
- Строка ширины холста под окном превью.
- Авто-скрытие скроллбаров: видны только когда картинка не влезает.
"""

import hashlib
import json
import math
import os
import time
import tkinter as tk
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont

from constants import PREVIEW_TEXT
from utils import parse_characters, create_checkerboard_background, get_color_rgba
from render.composer import (
    CharSpec, compose_full, compute_batch_geometry,
)
from ui.widgets import WheelSlider

SIGNATURE_KEYS = [
    "font_path", "font_size", "text_color", "text_opacity", "text_scale_x",
    "letter_spacing", "text_alignment", "transparent_text",
    "transparent_background", "background_color", "cutout_mode",
    "canvas_width_enabled", "canvas_width_delta",
    "gradient_enabled", "gradient_stops", "gradient_type", "gradient_angle",
    "pattern_enabled", "pattern_image_path", "pattern_scale",
    "pattern_offset_x", "pattern_offset_y", "pattern_angle", "pattern_blend_mode",
    "outline_outer_enabled", "outline_outer_color", "outline_outer_width",
    "outline_inner_enabled", "outline_inner_color", "outline_inner_width",
    "glow_outer_enabled", "glow_outer_color", "glow_outer_radius", "glow_outer_intensity",
    "glow_inner_enabled", "glow_inner_color", "glow_inner_radius", "glow_inner_intensity",
    "glow_inner_blend_mode",
    "extrude_enabled", "extrude_depth", "extrude_angle",
    "extrude_color_near", "extrude_color_far", "extrude_blend_mode",
    "shadow_enabled", "shadow_color", "shadow_distance", "shadow_direction",
    "shadow_blur", "shadow_blend_mode",
    "inner_shadow_enabled", "inner_shadow_color", "inner_shadow_distance",
    "inner_shadow_direction", "inner_shadow_blur", "inner_shadow_blend_mode",
    "emboss_enabled", "emboss_depth", "emboss_blur", "emboss_angle",
    "emboss_highlight", "emboss_shadow",
    "rotation_angle",
    "skew_enabled", "skew_x", "skew_y",
    "perspective_enabled", "perspective_x", "perspective_y",
    "arc_text_enabled", "arc_radius", "arc_start_angle",
    "arc_clockwise", "arc_flip",
    "halftone_enabled", "halftone_cell_size", "halftone_dot_scale", "halftone_angle",
    "reflection_enabled", "reflection_gap", "reflection_opacity", "reflection_fade",
    "glitch_enabled", "glitch_rgb_shift", "glitch_slice_intensity", "glitch_seed",
    "icon_mode",
]


GRID_COLUMNS = 5
GRID_TILE_W = 146
GRID_TILE_H = 180
GRID_PREVIEW_H = 108
GRID_GAP = 8
GRID_PAD = 10

DEFAULT_STRING_PREVIEW = '10:08:35'
STRING_SPACING_MIN = -500
STRING_SPACING_MAX = 500


def _grid_font(size, bold=False):
    try:
        name = 'arialbd.ttf' if bold else 'arial.ttf'
        return ImageFont.truetype(name, size)
    except Exception:
        return ImageFont.load_default()


def _fit_grid_text(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    short = text
    while short and draw.textlength(short + '…', font=font) > max_width:
        short = short[:-1]
    return (short + '…') if short else '…'


def _draw_centered_text(draw, x_center, y, text, font, fill):
    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]
    draw.text((x_center - width / 2 - box[0], y - box[1]), text,
              fill=fill, font=font)


def render_grid_sheet(entries, selected_index, clipped_text, error_text,
                      dark=True):
    # Собирает контактный лист 5 колонок и координаты плиток для кликов.
    entries = list(entries) or [{'image': None, 'label': '', 'clipped': False}]
    rows = max(1, math.ceil(len(entries) / GRID_COLUMNS))
    sheet_w = GRID_PAD * 2 + GRID_COLUMNS * GRID_TILE_W + (GRID_COLUMNS - 1) * GRID_GAP
    sheet_h = GRID_PAD * 2 + rows * GRID_TILE_H + (rows - 1) * GRID_GAP

    sheet_bg = '#1a1a1a' if dark else '#e5e5e5'
    tile_bg = '#252525' if dark else '#f7f7f7'
    border = '#4a4a4a' if dark else '#b8b8b8'
    text_color = '#e8e8e8' if dark else '#222222'
    muted = '#9e9e9e' if dark else '#666666'
    accent = '#5b9bd5' if dark else '#1f538d'
    danger = '#ef5350' if dark else '#c62828'

    header_font = _grid_font(10, bold=True)
    size_font = _grid_font(10)
    status_font = _grid_font(9, bold=True)
    placeholder_font = _grid_font(20, bold=True)

    sheet = Image.new('RGBA', (sheet_w, sheet_h), sheet_bg)
    draw = ImageDraw.Draw(sheet)
    inner_w = GRID_TILE_W - 16
    checker = create_checkerboard_background(inner_w, GRID_PREVIEW_H, 6)
    cells = []

    for idx, entry in enumerate(entries):
        row, col = divmod(idx, GRID_COLUMNS)
        tx = GRID_PAD + col * (GRID_TILE_W + GRID_GAP)
        ty = GRID_PAD + row * (GRID_TILE_H + GRID_GAP)
        x1 = tx + GRID_TILE_W - 1
        y1 = ty + GRID_TILE_H - 1
        cells.append((tx, ty, tx + GRID_TILE_W, ty + GRID_TILE_H))

        draw.rounded_rectangle([tx, ty, x1, y1], radius=8,
                               fill=tile_bg, outline=border, width=1)

        label = _fit_grid_text(draw, str(entry.get('label', '')),
                               header_font, GRID_TILE_W - 18)
        draw.text((tx + 9, ty + 7), label, fill=text_color, font=header_font)

        image = entry.get('image')
        clipped = bool(entry.get('clipped'))
        has_error = bool(entry.get('error'))
        px = tx + 8
        py = ty + 25

        if image is not None:
            preview = checker.copy()
            scale = min(inner_w / max(1, image.width),
                        GRID_PREVIEW_H / max(1, image.height))
            nw = max(1, int(round(image.width * scale)))
            nh = max(1, int(round(image.height * scale)))
            thumb = image.convert('RGBA')
            if thumb.size != (nw, nh):
                thumb = thumb.resize((nw, nh), Image.Resampling.LANCZOS)
            preview.alpha_composite(thumb, ((inner_w - nw) // 2,
                                            (GRID_PREVIEW_H - nh) // 2))
            sheet.alpha_composite(preview, (px, py))
            _draw_centered_text(
                draw, tx + GRID_TILE_W / 2, py + GRID_PREVIEW_H + 5,
                f'{image.width} × {image.height} px', size_font, text_color,
            )
            if clipped:
                _draw_centered_text(
                    draw, tx + GRID_TILE_W / 2, py + GRID_PREVIEW_H + 23,
                    '! ' + clipped_text, status_font, danger,
                )
        elif has_error:
            _draw_centered_text(
                draw, tx + GRID_TILE_W / 2, py + GRID_PREVIEW_H / 2 - 8,
                error_text, status_font, danger,
            )
        else:
            _draw_centered_text(
                draw, tx + GRID_TILE_W / 2, py + GRID_PREVIEW_H / 2 - 14,
                '…', placeholder_font, muted,
            )

        if idx == selected_index:
            draw.rounded_rectangle([tx, ty, x1, y1], radius=8,
                                   outline=accent, width=3)
        if clipped or has_error:
            inset = 4 if idx == selected_index else 1
            draw.rounded_rectangle(
                [tx + inset, ty + inset, x1 - inset, y1 - inset],
                radius=max(2, 8 - inset), outline=danger, width=2,
            )

    return sheet, cells


def _string_hint_image(text, dark, width=420, height=96):
    bg = '#1a1a1a' if dark else '#e5e5e5'
    fg = '#aaaaaa' if dark else '#555555'
    image = Image.new('RGBA', (width, height), bg)
    draw = ImageDraw.Draw(image)
    font = _grid_font(14)
    _draw_centered_text(draw, width / 2, height / 2 - 8,
                        text, font, fg)
    return image


def _string_placeholder_piece(size, kind, dark):
    width = max(1, int(size[0]) if size else 1)
    height = max(1, int(size[1]) if size else 1)
    image = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    if kind == 'missing':
        fill = (198, 40, 40, 105) if dark else (255, 205, 205, 190)
        outline = (239, 83, 80, 255) if dark else (198, 40, 40, 255)
        mark = '?'
    else:
        fill = (110, 110, 110, 70) if dark else (160, 160, 160, 80)
        outline = (150, 150, 150, 210) if dark else (105, 105, 105, 210)
        mark = '…'

    border = max(1, min(3, min(width, height) // 12))
    draw.rectangle([0, 0, width - 1, height - 1],
                   fill=fill, outline=outline, width=border)
    if width >= 18 and height >= 18:
        font = _grid_font(max(10, min(28, min(width, height) // 2)),
                          bold=True)
        _draw_centered_text(draw, width / 2, height / 2 - 1,
                            mark, font, outline)
    return image


def render_string_preview(text, glyph_results, spacing, transparent_background,
                          background_color, dark, empty_text,
                          valid_chars=None, missing_chars=None,
                          glyph_size=None):
    # Собирает строку только из готовых изображений символов. Каждый
    # фрагмент сохраняет размер своего изображения; шрифт здесь не
    # используется и отсутствующие символы заново не рендерятся.
    empty = not text or not text.strip()
    sheet_bg = '#1a1a1a' if dark else '#e5e5e5'
    text_color = '#e8e8e8' if dark else '#222222'
    muted = '#9e9e9e' if dark else '#666666'

    if empty:
        image = _string_hint_image(empty_text, dark)
        draw = ImageDraw.Draw(image)
        _draw_centered_text(draw, image.width / 2, 20,
                            DEFAULT_STRING_PREVIEW, _grid_font(20, bold=True),
                            text_color)
        return image

    pieces = {}
    failed = set()
    max_height = 0
    first_size = None
    for ch, result in glyph_results.items():
        image = result.get('image') if result else None
        if image is None:
            if result and result.get('error'):
                failed.add(ch)
            continue
        image = image.convert('RGBA')
        pieces[ch] = image
        first_size = first_size or image.size
        max_height = max(max_height, image.height)

    default_size = glyph_size or first_size or (24, 24)
    if max_height <= 0:
        max_height = max(1, int(default_size[1]))

    valid = set(valid_chars) if valid_chars is not None else None
    missing = set(missing_chars) if missing_chars is not None else set()
    missing.update(failed)

    cursor = 0.0
    min_x = 0.0
    max_x = 0.0
    placements = []
    space_advance = max(6, int(round(max_height * 0.28)))

    for ch in text:
        if ch.isspace():
            cursor += space_advance + spacing
            continue
        piece = pieces.get(ch)
        if piece is None:
            if ch in missing:
                piece = _string_placeholder_piece(
                    default_size, 'missing', dark
                )
            elif valid is not None and ch in valid:
                piece = _string_placeholder_piece(
                    default_size, 'pending', dark
                )
            else:
                continue
        if piece is None:
            continue
        x = cursor
        placements.append((piece, x, 0))
        min_x = min(min_x, x)
        max_x = max(max_x, x + piece.width)
        max_height = max(max_height, piece.height)
        cursor += piece.width + spacing

    if not placements:
        return _string_hint_image('…', dark, width=240)

    pad = 10
    out_w = max(1, int(round(max_x - min_x)) + pad * 2)
    out_h = max(1, int(max_height) + pad * 2)
    if transparent_background:
        bg = (0, 0, 0, 0)
    else:
        bg = get_color_rgba(background_color or sheet_bg)
    result = Image.new('RGBA', (out_w, out_h), bg)
    for piece, x, top in placements:
        dest_x = int(round(x - min_x)) + pad
        dest_y = int(top) + pad
        result.alpha_composite(piece, (dest_x, dest_y))
    return result


class PreviewPanel(ctk.CTkFrame):
    def __init__(self, parent, settings, i18n, main_window):
        super().__init__(parent)
        self.settings = settings
        self.i18n = i18n
        self.main_window = main_window

        self.zoom = 100
        self.current_index = 0
        self.view_mode = 'single'
        self._callbacks = []
        self.rendered_specs = []
        self.rendered_size = None

        self._cached_full_image = None
        self._cached_signature = None
        self._cached_is_transparent_bg = False

        self._grid_signature = None
        self._grid_all_specs = []
        self._grid_results = []
        self._grid_batch_geom = None
        self._grid_next_index = 0
        self._grid_render_job = None
        self._grid_render_token = 0
        self._grid_sheet_image = None
        self._grid_sheet_key = None
        self._grid_cells = []

        self.string_spacing = 0
        self._string_signature = None
        self._string_raw = ''
        self._string_results = {}
        self._string_pending = []
        self._string_next_index = 0
        self._string_specs = {}
        self._string_batch_geom = None
        self._string_valid_chars = set()
        self._string_missing_chars = set()
        self._string_render_job = None
        self._string_render_token = 0
        self._string_image = None
        self._string_assembly_key = None

        self._display_photo = None
        self._canvas_img_id = None
        self._drag_start = None
        self._drag_moved = False
        self._display_origin = (0, 0)
        self._display_size = (0, 0)

        self._render_job = None
        self._canvas_bg_applied = None

        # Флаги видимости скроллбаров.
        self._vbar_visible = True
        self._hbar_visible = True

        self._create_widgets()

    def add_callback(self, callback):
        self._callbacks.append(callback)

    def _view_mode_label(self, mode):
        key = {
            'single': 'preview_single',
            'grid': 'preview_grid',
            'string': 'preview_string',
        }.get(mode, 'preview_single')
        return self.i18n.tr(key)

    def retranslate(self):
        """
        Обновить i18n-тексты внутри панели превью при смене языка
        (см. MainWindow._retranslate_ui). Обновляется только то, что
        создано внутри PreviewPanel (чекбокс ширины холста).
        """
        self.canvas_width_check.configure(
            text=self.i18n.tr("canvas_width_delta")
        )

        values = [
            self._view_mode_label('single'),
            self._view_mode_label('grid'),
            self._view_mode_label('string'),
        ]
        self.view_mode_switch.configure(values=values)
        mode_index = {'single': 0, 'grid': 1, 'string': 2}
        self.view_mode_switch.set(values[mode_index.get(self.view_mode, 0)])
        self.string_text_label.configure(text=self.i18n.tr('preview_string_text'))
        self.string_spacing_label.configure(
            text=self.i18n.tr('preview_string_spacing')
        )
        self._grid_sheet_key = None
        self._string_assembly_key = None

    # ============================================================
    #  Виджеты
    # ============================================================

    def _create_widgets(self):
        # --- Верхняя панель: zoom (слева) + навигация (справа) ---
        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.pack(fill="x", padx=15, pady=(10, 5))

        zoom_frame = ctk.CTkFrame(toolbar, fg_color="transparent")
        zoom_frame.pack(side="left")

        ctk.CTkLabel(zoom_frame, text="🔍",
                     font=("Arial", 12)).pack(side="left", padx=(0, 4))

        self.zoom_slider = WheelSlider(
            zoom_frame, from_=10, to=1000,
            number_of_steps=990, width=140,
            command=self._on_zoom,
        )
        self.zoom_slider.set(100)
        self.zoom_slider.pack(side="left")

        self.zoom_entry = ctk.CTkEntry(zoom_frame, width=48)
        self.zoom_entry.insert(0, "100")
        self.zoom_entry.pack(side="left", padx=(6, 2))
        self.zoom_entry.bind("<KeyRelease>", self._on_zoom_entry)

        ctk.CTkLabel(zoom_frame, text="%",
                     font=("Arial", 11)).pack(side="left")

        self.view_mode_switch = ctk.CTkSegmentedButton(
            toolbar,
            values=[
                self.i18n.tr("preview_single"),
                self.i18n.tr("preview_grid"),
                self.i18n.tr("preview_string"),
            ],
            command=self._on_view_mode_change,
            height=28,
            font=("Arial", 12),
        )
        self.view_mode_switch.set(self.i18n.tr("preview_single"))
        self.view_mode_switch.pack(side="left", padx=(16, 0))

        nav = ctk.CTkFrame(toolbar, fg_color="transparent")
        nav.pack(side="right")
        self.nav_frame = nav

        ctk.CTkButton(nav, text="◀", width=32, height=26,
                      font=("Arial", 12, "bold"),
                      command=self._prev).pack(side="left", padx=(0, 6))

        self.index_label = ctk.CTkLabel(nav, text="1/1",
                                         font=("Arial", 11), width=48)
        self.index_label.pack(side="left")

        ctk.CTkButton(nav, text="▶", width=32, height=26,
                      font=("Arial", 12, "bold"),
                      command=self._next).pack(side="left", padx=(6, 0))

        # --- Компактные параметры строки в верхней панели ---
        self.string_controls = ctk.CTkFrame(toolbar, fg_color='transparent')
        self.string_text_label = ctk.CTkLabel(
            self.string_controls, text=self.i18n.tr("preview_string_text"),
            font=("Arial", 11, "bold"),
        )
        self.string_text_label.pack(side='left', padx=(0, 4))
        self.string_entry = ctk.CTkEntry(
            self.string_controls, font=("Arial", 13), height=28, width=100,
        )
        self.string_entry.insert(0, DEFAULT_STRING_PREVIEW)
        self.string_entry.bind("<KeyRelease>", self._on_string_text_change)

        self.string_spacing_label = ctk.CTkLabel(
            self.string_controls, text=self.i18n.tr("preview_string_spacing"),
            font=("Arial", 11, "bold"),
        )
        self.string_spacing_entry = ctk.CTkEntry(
            self.string_controls, width=42, height=28,
        )
        self.string_spacing_entry.insert(0, str(self.string_spacing))
        self.string_spacing_entry.bind("<KeyRelease>",
                                       self._on_string_spacing_entry)
        self.string_spacing_slider = WheelSlider(
            self.string_controls,
            from_=STRING_SPACING_MIN, to=STRING_SPACING_MAX,
            number_of_steps=STRING_SPACING_MAX - STRING_SPACING_MIN,
            width=72, wheel_step=5,
            command=self._on_string_spacing_slider,
        )
        self.string_spacing_slider.set(self.string_spacing)
        self.string_unit_label = ctk.CTkLabel(
            self.string_controls, text="px", font=("Arial", 10)
        )

        self.string_spacing_slider.pack(side='right')
        self.string_unit_label.pack(side='right', padx=(3, 0))
        self.string_spacing_entry.pack(side='right', padx=(0, 3))
        self.string_spacing_label.pack(side='right', padx=(10, 4))
        self.string_entry.pack(side='left', fill='x', expand=True,
                               padx=(0, 6))

        # --- Область превью (canvas + скроллбары) ---
        self.center_frame = ctk.CTkFrame(
            self,
            fg_color="#1a1a1a" if ctk.get_appearance_mode() == "Dark" else "#e5e5e5",
        )
        self.center_frame.pack(fill="both", expand=True, padx=15, pady=(0, 5))
        self.center_frame.pack_propagate(False)

        self.center_frame.grid_rowconfigure(0, weight=1)
        self.center_frame.grid_columnconfigure(0, weight=1)

        is_dark = ctk.get_appearance_mode() == "Dark"
        canvas_bg = "#1a1a1a" if is_dark else "#e5e5e5"

        self.canvas = tk.Canvas(
            self.center_frame,
            bg=canvas_bg,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.grid(row=0, column=0, sticky="nsew")

        self.vbar = ctk.CTkScrollbar(self.center_frame, orientation="vertical",
                                      command=self.canvas.yview)
        self.vbar.grid(row=0, column=1, sticky="ns")

        self.hbar = ctk.CTkScrollbar(self.center_frame, orientation="horizontal",
                                      command=self.canvas.xview)
        self.hbar.grid(row=1, column=0, sticky="ew")

        self.canvas.configure(yscrollcommand=self.vbar.set,
                              xscrollcommand=self.hbar.set)

        # --- События мыши ---
        self.canvas.bind("<ButtonPress-1>", self._on_drag_start)
        self.canvas.bind("<B1-Motion>", self._on_drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_drag_end)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", self._on_wheel_linux_up)
        self.canvas.bind("<Button-5>", self._on_wheel_linux_down)
        self.canvas.bind("<Shift-MouseWheel>", self._on_wheel_shift)
        self.canvas.bind("<Control-MouseWheel>", self._on_wheel_ctrl)

        # Ресайз canvas → пересчёт видимости скроллбаров.
        self.canvas.bind("<Configure>",
                          lambda e: self.after(50, self._on_canvas_resized),
                          add="+")

        # --- Строка ширины холста (delta) — под canvas ---
        canvas_row = ctk.CTkFrame(self, fg_color="transparent")
        canvas_row.pack(fill="x", padx=15, pady=(0, 10))

        self.canvas_width_enabled_var = ctk.BooleanVar(
            value=getattr(self.settings, "canvas_width_enabled", False)
        )
        self.canvas_width_check = ctk.CTkCheckBox(
            canvas_row,
            text=self.i18n.tr("canvas_width_delta"),
            variable=self.canvas_width_enabled_var,
            command=self._on_canvas_width_toggle,
            checkbox_height=18, checkbox_width=18,
        )
        self.canvas_width_check.pack(side="left")

        current_delta = getattr(self.settings, "canvas_width_delta",
                                getattr(self.settings, "canvas_width", 0))

        self.canvas_width_entry = ctk.CTkEntry(canvas_row, width=50)
        self.canvas_width_entry.insert(0, str(current_delta))
        self.canvas_width_entry.pack(side="left", padx=(10, 5))
        self.canvas_width_entry.bind("<KeyRelease>", self._on_canvas_width_change)

        ctk.CTkLabel(canvas_row, text="px",
                     font=("Arial", 10)).pack(side="left")

        self.canvas_width_slider = WheelSlider(
            canvas_row, from_=-1000, to=1000, number_of_steps=2000,
            width=140,
        )
        self.canvas_width_slider.pack(side="left", padx=(10, 0))
        self.canvas_width_slider.set(current_delta)
        self.canvas_width_slider.configure(command=self._on_canvas_width_slider)

        ctk.CTkFrame(canvas_row, fg_color="transparent", height=1).pack(
            side="left", fill="x", expand=True
        )

        self.bind("<Configure>", lambda e: self.update())

    # ============================================================
    #  Обработчики ширины холста
    # ============================================================

    def _on_canvas_width_toggle(self):
        self.settings.canvas_width_enabled = self.canvas_width_enabled_var.get()
        self.update()

    def _on_canvas_width_change(self, event):
        try:
            val = int(self.canvas_width_entry.get())
            val = max(-1000, min(1000, val))
            self.canvas_width_slider.set(val)
            self.settings.canvas_width_delta = val
            self.update()
        except ValueError:
            pass

    def _on_canvas_width_slider(self, value):
        val = int(value)
        self.canvas_width_entry.delete(0, "end")
        self.canvas_width_entry.insert(0, str(val))
        self.settings.canvas_width_delta = val
        self.update()

    # ============================================================
    #  Режим предпросмотра
    # ============================================================

    def _on_view_mode_change(self, value):
        labels = {
            self._view_mode_label(mode): mode
            for mode in ('single', 'grid', 'string')
        }
        new_mode = labels.get(value, 'single')
        if new_mode == 'string' and self.settings.icon_mode:
            new_mode = 'single'
        if new_mode == self.view_mode:
            self.view_mode_switch.set(self._view_mode_label(self.view_mode))
            return
        if self.view_mode == 'grid' and new_mode != 'grid':
            self._cancel_grid_render()
        if self.view_mode == 'string' and new_mode != 'string':
            self._cancel_string_render()
        if new_mode == 'single':
            self._cancel_grid_render()
        self.view_mode = new_mode
        self.view_mode_switch.set(self._view_mode_label(self.view_mode))
        self._sync_view_controls()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.update()

    def _sync_view_controls(self):
        if self.view_mode == 'string':
            if self.nav_frame.winfo_ismapped():
                self.nav_frame.pack_forget()
            if not self.string_controls.winfo_ismapped():
                self.string_controls.pack(
                    side='left', fill='x', expand=True,
                    padx=(12, 0), after=self.view_mode_switch,
                )
        else:
            if self.string_controls.winfo_ismapped():
                self.string_controls.pack_forget()
            if not self.nav_frame.winfo_ismapped():
                self.nav_frame.pack(side='right')

    def _on_string_text_change(self, event=None):
        self.update()

    def _on_string_spacing_slider(self, value):
        val = max(STRING_SPACING_MIN,
                  min(STRING_SPACING_MAX, int(round(value))))
        self.string_spacing = val
        self.string_spacing_entry.delete(0, 'end')
        self.string_spacing_entry.insert(0, str(val))
        self._string_assembly_key = None
        self.update()

    def _on_string_spacing_entry(self, event=None):
        try:
            val = int(self.string_spacing_entry.get().strip())
        except ValueError:
            return
        val = max(STRING_SPACING_MIN, min(STRING_SPACING_MAX, val))
        if self.string_spacing_entry.get() != str(val):
            self.string_spacing_entry.delete(0, 'end')
            self.string_spacing_entry.insert(0, str(val))
        self.string_spacing = val
        self.string_spacing_slider.set(val)
        self._string_assembly_key = None
        self.update()

    # ============================================================
    #  Навигация
    # ============================================================

    def _prev(self):
        self.current_index -= 1
        self.update()

    def _next(self):
        self.current_index += 1
        self.update()

    # ============================================================
    #  Зум
    # ============================================================

    def _on_zoom(self, value):
        self.zoom = int(value)
        self.zoom_entry.delete(0, "end")
        self.zoom_entry.insert(0, str(self.zoom))
        self._draw_zoomed()

    def _on_zoom_entry(self, event):
        try:
            v = int(self.zoom_entry.get())
            v = max(10, min(1000, v))
            self.zoom = v
            self.zoom_slider.set(v)
            self._draw_zoomed()
        except ValueError:
            pass

    def _set_zoom(self, value):
        v = max(10, min(1000, int(value)))
        self.zoom = v
        self.zoom_slider.set(v)
        self.zoom_entry.delete(0, "end")
        self.zoom_entry.insert(0, str(v))
        self._draw_zoomed()

    # ============================================================
    #  Мышь
    # ============================================================

    def _on_drag_start(self, event):
        self._drag_start = (event.x, event.y)
        self._drag_moved = False
        self.canvas.scan_mark(event.x, event.y)

    def _on_drag_move(self, event):
        if self._drag_start is None:
            return
        if not self._drag_moved:
            dx = abs(event.x - self._drag_start[0])
            dy = abs(event.y - self._drag_start[1])
            if dx <= 3 and dy <= 3:
                return
            self._drag_moved = True
            self.canvas.configure(cursor="fleur")
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _on_drag_end(self, event):
        was_click = self._drag_start is not None and not self._drag_moved
        self._drag_start = None
        self._drag_moved = False
        self.canvas.configure(cursor="")
        if was_click and self.view_mode == "grid":
            self._select_grid_at(event.x, event.y)

    def _select_grid_at(self, x, y):
        if self._grid_sheet_image is None or not self._grid_cells:
            return
        zoom = max(0.01, self.zoom / 100.0)
        origin_x, origin_y = self._display_origin
        sheet_x = (self.canvas.canvasx(x) - origin_x) / zoom
        sheet_y = (self.canvas.canvasy(y) - origin_y) / zoom
        for idx, (x0, y0, x1, y1) in enumerate(self._grid_cells):
            if x0 <= sheet_x <= x1 and y0 <= sheet_y <= y1:
                self.current_index = idx
                self._cancel_grid_render()
                self.view_mode = 'single'
                self.view_mode_switch.set(self.i18n.tr('preview_single'))
                self.update()
                return

    def _on_wheel(self, event):
        if event.state & 0x0004:
            self._zoom_at_cursor(event, +120 if event.delta > 0 else -120)
            return
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _on_wheel_shift(self, event):
        self.canvas.xview_scroll(int(-event.delta / 120), "units")

    def _on_wheel_ctrl(self, event):
        self._zoom_at_cursor(event, +120 if event.delta > 0 else -120)

    def _on_wheel_linux_up(self, event):
        self.canvas.yview_scroll(-1, "units")

    def _on_wheel_linux_down(self, event):
        self.canvas.yview_scroll(+1, "units")

    def _zoom_at_cursor(self, event, delta):
        old_zoom = self.zoom
        self._set_zoom(self.zoom + (50 if delta > 0 else -50))
        if old_zoom == self.zoom:
            return
        try:
            cx = self.canvas.canvasx(event.x)
            cy = self.canvas.canvasy(event.y)
            sx = cx / max(1, self._display_size[0])
            sy = cy / max(1, self._display_size[1])
            self.canvas.xview_moveto(max(0.0, sx - event.x / max(1, self._display_size[0])))
            self.canvas.yview_moveto(max(0.0, sy - event.y / max(1, self._display_size[1])))
        except Exception:
            pass

    # ============================================================
    #  Перерисовка (с debounce)
    # ============================================================

    def update(self):
        if self._render_job is not None:
            try:
                self.after_cancel(self._render_job)
            except Exception:
                pass
        self._render_job = self.after(40, self._render_preview_now)

    def _render_preview_now(self):
        self._render_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self._render_preview()
        except Exception as e:
            import traceback
            print(f"Preview error: {e}")
            traceback.print_exc()

    def _get_all_specs(self):
        icon_paths = getattr(self.main_window, 'loaded_icon_paths', [])
        if self.settings.icon_mode and icon_paths:
            return [CharSpec(icon_path=p, index=i)
                    for i, p in enumerate(icon_paths, 1)]

        entry = getattr(self.main_window, 'characters_entry', None)
        raw = entry.get() if entry else ""
        chars = parse_characters(raw) if raw else parse_characters(PREVIEW_TEXT)
        if not chars:
            chars = parse_characters(PREVIEW_TEXT)
        return [CharSpec(text=ch, index=i) for i, ch in enumerate(chars, 1)]

    def filename_preview_data(self):
        if self.settings.icon_mode:
            icon_paths = getattr(self.main_window, 'loaded_icon_paths', [])
            if not icon_paths:
                return [], None
            specs = [
                CharSpec(icon_path=path, index=index)
                for index, path in enumerate(icon_paths, 1)
            ]
            index = self.current_index % len(specs)
            geom = compute_batch_geometry([specs[index]], self.settings)
            size = (geom.canvas_w, geom.canvas_h)
            return specs[:index + 1], size

        if self.view_mode == 'string':
            entry = getattr(self.main_window, 'characters_entry', None)
            if entry is None or not entry.get().strip():
                return [], None
            all_specs = self._get_all_specs()
            if not all_specs:
                return [], None
            if self._string_batch_geom is not None:
                size = (
                    self._string_batch_geom.canvas_w,
                    self._string_batch_geom.canvas_h,
                )
            else:
                geom = compute_batch_geometry(all_specs, self.settings)
                size = (geom.canvas_w, geom.canvas_h)
            index = self.current_index % len(all_specs)
            return all_specs[:index + 1], size

        return self.rendered_specs, self.rendered_size

    def _signature(self, spec, all_specs):
        d = {k: getattr(self.settings, k, None) for k in SIGNATURE_KEYS}
        d["_spec_text"] = spec.text
        d["_spec_icon"] = spec.icon_path
        d["_spec_index"] = spec.index
        d["_batch_size"] = len(all_specs)
        d["_batch_keys"] = [
            s.text if s.text is not None else s.icon_path
            for s in all_specs
        ]
        s = json.dumps(d, sort_keys=True, default=str)
        return hashlib.md5(s.encode("utf-8")).hexdigest()

    def _render_preview(self):
        if self.view_mode == 'string':
            if self.settings.icon_mode:
                self._cancel_string_render()
                self.view_mode = 'single'
                self.view_mode_switch.set(self._view_mode_label('single'))
                self._sync_view_controls()
            else:
                self._render_string()
                return
        if self.view_mode == 'grid':
            self._render_grid()
            return
        all_specs = self._get_all_specs()
        total = len(all_specs)
        self.current_index %= total
        spec = all_specs[self.current_index]
        self.index_label.configure(text=f"{self.current_index + 1}/{total}")

        sig = self._signature(spec, all_specs)
        if sig != self._cached_signature or self._cached_full_image is None:
            if self.settings.icon_mode:
                self._cached_full_image = compose_full(spec, self.settings)
            else:
                batch_geom = compute_batch_geometry(all_specs, self.settings)
                self._cached_full_image = compose_full(
                    spec, self.settings, geom=batch_geom
                )
            self._cached_signature = sig
            self._cached_is_transparent_bg = self.settings.transparent_background
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)

        self._draw_zoomed()
        self.rendered_specs = all_specs[:self.current_index + 1]
        self.rendered_size = self._cached_full_image.size
        for callback in self._callbacks:
            callback()

    def _grid_signature_for(self, specs):
        d = {k: getattr(self.settings, k, None) for k in SIGNATURE_KEYS}
        d["_grid_specs"] = [
            (s.text, s.icon_path, s.index) for s in specs
        ]
        d["_view_mode"] = "grid"
        raw = json.dumps(d, sort_keys=True, default=str)
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def _cancel_grid_render(self):
        self._grid_render_token += 1
        if self._grid_render_job is not None:
            try:
                self.after_cancel(self._grid_render_job)
            except Exception:
                pass
            self._grid_render_job = None

    def _grid_entry_label(self, spec):
        if spec.icon_path:
            display = os.path.basename(spec.icon_path)
        else:
            display = spec.text or ""
            if len(display) == 1 and display.isspace():
                display = f"U+{ord(display):04X}"
        return f"#{spec.index}  {display}"

    def _render_grid(self):
        all_specs = self._get_all_specs()
        total = len(all_specs)
        self.current_index %= total
        self.index_label.configure(text=f"{self.current_index + 1}/{total}")
        sig = self._grid_signature_for(all_specs)

        if sig != self._grid_signature or len(self._grid_results) != total:
            self._cancel_grid_render()
            self._grid_signature = sig
            self._grid_all_specs = all_specs
            self._grid_results = [None] * total
            self._grid_batch_geom = (
                None if self.settings.icon_mode
                else compute_batch_geometry(all_specs, self.settings)
            )
            self._grid_next_index = 0
            self._grid_sheet_image = None
            self._grid_sheet_key = None
            self._canvas_img_id = None
            self._ensure_grid_sheet()
            self._draw_zoomed()
            self._publish_grid_state(all_specs)
            self._start_grid_chunk()
            return

        self._grid_all_specs = all_specs
        self._ensure_grid_sheet()
        self._draw_zoomed()
        self._publish_grid_state(all_specs)
        if (self._grid_next_index < total
                and self._grid_render_job is None
                and any(r is None for r in self._grid_results)):
            self._start_grid_chunk()

    def _start_grid_chunk(self):
        token = self._grid_render_token
        self._grid_render_job = self.after(
            1, lambda: self._render_grid_chunk(token)
        )

    def _render_grid_chunk(self, token):
        self._grid_render_job = None
        if token != self._grid_render_token:
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return

        total = len(self._grid_results)
        started = time.perf_counter()
        while self._grid_next_index < total:
            idx = self._grid_next_index
            spec = self._grid_all_specs[idx]
            try:
                if self._grid_batch_geom is None:
                    img, info = compose_full(
                        spec, self.settings, return_info=True
                    )
                else:
                    img, info = compose_full(
                        spec, self.settings, geom=self._grid_batch_geom,
                        return_info=True,
                    )
                self._grid_results[idx] = {
                    "image": img,
                    "clipped": bool(info.get("clipped")),
                    "error": False,
                }
            except Exception as e:
                print(f"Preview grid error [{spec.index}]: {e}")
                self._grid_results[idx] = {
                    "image": None, "clipped": False, "error": True,
                }
            self._grid_next_index += 1
            if time.perf_counter() - started >= 0.06:
                break

        self._ensure_grid_sheet()
        if self.view_mode == 'grid':
            self._draw_zoomed()
            self._publish_grid_state(self._grid_all_specs)
        if self._grid_next_index < total:
            self._start_grid_chunk()

    def _ensure_grid_sheet(self):
        if not self._grid_results:
            return
        completed = sum(1 for r in self._grid_results if r is not None)
        lang = getattr(self.i18n, 'current_lang', self.settings.language)
        key = (
            self._grid_signature, self.current_index,
            ctk.get_appearance_mode(), lang, completed,
            len(self._grid_results),
        )
        if key == self._grid_sheet_key and self._grid_sheet_image is not None:
            return

        entries = []
        for spec, result in zip(self._grid_all_specs, self._grid_results):
            entry = {'label': self._grid_entry_label(spec)}
            if result is None:
                entry.update({'image': None, 'clipped': False, 'error': False})
            else:
                entry.update(result)
            entries.append(entry)

        sheet, cells = render_grid_sheet(
            entries,
            self.current_index,
            self.i18n.tr('preview_clipped'),
            self.i18n.tr('error'),
            dark=ctk.get_appearance_mode() == 'Dark',
        )
        self._grid_sheet_image = sheet
        self._grid_cells = cells
        self._grid_sheet_key = key

    def _publish_grid_state(self, all_specs):
        size = None
        result = (self._grid_results[self.current_index]
                  if self.current_index < len(self._grid_results) else None)
        if result and result.get('image') is not None:
            size = result['image'].size
        elif self._grid_batch_geom is not None:
            size = (self._grid_batch_geom.canvas_w,
                    self._grid_batch_geom.canvas_h)
        else:
            try:
                geom = compute_batch_geometry(
                    [all_specs[self.current_index]], self.settings
                )
                size = (geom.canvas_w, geom.canvas_h)
            except Exception:
                size = None

        self.rendered_specs = all_specs[:self.current_index + 1]
        self.rendered_size = size
        for callback in self._callbacks:
            callback()

    def _cancel_string_render(self):
        self._string_render_token += 1
        if self._string_render_job is not None:
            try:
                self.after_cancel(self._string_render_job)
            except Exception:
                pass
            self._string_render_job = None

    def _string_signature_for(self, specs):
        d = {k: getattr(self.settings, k, None) for k in SIGNATURE_KEYS}
        d['_string_specs'] = [
            (s.text, s.icon_path, s.index) for s in specs
        ]
        raw = json.dumps(d, sort_keys=True, default=str)
        return hashlib.md5(raw.encode('utf-8')).hexdigest()

    def _render_string(self):
        raw = self.string_entry.get() if hasattr(self, 'string_entry') else ''
        needed = []
        for ch in raw:
            if not ch.isspace() and ch not in needed:
                needed.append(ch)

        base_specs = self._get_all_specs()
        by_text = {}
        for spec in base_specs:
            if spec.text is not None and spec.text not in by_text:
                by_text[spec.text] = spec

        valid_chars = set(by_text)
        missing_chars = {ch for ch in needed if ch not in valid_chars}
        sig = self._string_signature_for(base_specs)
        self._string_raw = raw
        self._string_valid_chars = valid_chars
        self._string_missing_chars = missing_chars

        if sig != self._string_signature:
            self._cancel_string_render()
            self._string_signature = sig
            self._string_results = {}
            self._string_pending = []
            self._string_specs = {}
            self._string_batch_geom = compute_batch_geometry(
                base_specs, self.settings
            )
            self._string_image = None
            self._string_assembly_key = None
            self._canvas_img_id = None

        self._string_specs = {
            ch: by_text[ch] for ch in needed if ch in by_text
        }
        pending = []
        for ch in needed:
            if ch in by_text and ch not in self._string_results:
                pending.append(ch)
        self._string_pending = pending
        self._string_next_index = 0

        self._ensure_string_image()
        self._draw_zoomed()
        self._publish_string_state()
        if self._string_pending and self._string_render_job is None:
            self._start_string_chunk()

    def _start_string_chunk(self):
        token = self._string_render_token
        self._string_render_job = self.after(
            1, lambda: self._render_string_chunk(token)
        )

    def _render_string_chunk(self, token):
        self._string_render_job = None
        if token != self._string_render_token:
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return

        started = time.perf_counter()
        total = len(self._string_pending)
        while self._string_next_index < total:
            ch = self._string_pending[self._string_next_index]
            spec = self._string_specs[ch]
            try:
                img, info = compose_full(
                    spec, self.settings, geom=self._string_batch_geom,
                    return_info=True,
                )
                self._string_results[ch] = {
                    'image': img,
                    'clipped': bool(info.get('clipped')),
                    'error': False,
                }
            except Exception as e:
                print(f"Preview string error [{ch!r}]: {e}")
                self._string_results[ch] = {
                    'image': None, 'clipped': False, 'error': True,
                }
            self._string_next_index += 1
            if time.perf_counter() - started >= 0.06:
                break

        self._string_assembly_key = None
        if self.view_mode == 'string':
            self._ensure_string_image()
            self._draw_zoomed()
            self._publish_string_state()
        if self._string_next_index < total:
            self._start_string_chunk()

    def _ensure_string_image(self):
        dark = ctk.get_appearance_mode() == 'Dark'
        lang = getattr(self.i18n, 'current_lang', self.settings.language)
        completed = sum(
            1 for result in self._string_results.values()
            if result and result.get('image') is not None
        )
        key = (
            self._string_signature, self._string_raw, self.string_spacing,
            self.settings.transparent_background,
            self.settings.background_color, dark, lang,
            len(self._string_results), completed,
        )
        if key == self._string_assembly_key and self._string_image is not None:
            return
        glyph_size = None
        if self._string_batch_geom is not None:
            glyph_size = (
                self._string_batch_geom.canvas_w,
                self._string_batch_geom.canvas_h,
            )
        self._string_image = render_string_preview(
            self._string_raw,
            self._string_results,
            self.string_spacing,
            self.settings.transparent_background,
            self.settings.background_color,
            dark,
            self.i18n.tr('preview_string_empty'),
            valid_chars=self._string_valid_chars,
            missing_chars=self._string_missing_chars,
            glyph_size=glyph_size,
        )
        self._string_assembly_key = key
        self._cached_is_transparent_bg = self.settings.transparent_background

    def _publish_string_state(self):
        self.rendered_specs = []
        self.rendered_size = None
        for callback in self._callbacks:
            callback()

    def _sync_canvas_bg(self):
        is_dark = ctk.get_appearance_mode() == "Dark"
        bg_color = "#1a1a1a" if is_dark else "#e5e5e5"

        if self._canvas_bg_applied == bg_color:
            return
        self._canvas_bg_applied = bg_color

        try:
            self.canvas.configure(bg=bg_color)
        except Exception:
            pass
        try:
            self.center_frame.configure(fg_color=bg_color)
        except Exception:
            pass

    def _draw_zoomed(self):
        is_grid = self.view_mode == 'grid'
        if is_grid:
            full = self._grid_sheet_image
        elif self.view_mode == 'string':
            full = self._string_image
        else:
            full = self._cached_full_image
        if full is None:
            return

        self._sync_canvas_bg()

        z = self.zoom / 100.0
        if self.view_mode == 'string':
            canvas_w = self.canvas.winfo_width()
            canvas_h = self.canvas.winfo_height()
            if canvas_w > 120 and canvas_h > 120:
                fit = min((canvas_w - 110) / max(1, full.width),
                          (canvas_h - 110) / max(1, full.height), 1.0)
                z *= max(0.01, fit)
        target_w = max(1, int(round(full.width * z)))
        target_h = max(1, int(round(full.height * z)))

        if (target_w, target_h) == full.size:
            display = full
        else:
            display = full.resize((target_w, target_h), Image.Resampling.LANCZOS)

        if not is_grid and self._cached_is_transparent_bg:
            bg = create_checkerboard_background(display.width, display.height, 6)
            bg.alpha_composite(display)
            display = bg

        if is_grid:
            framed = display
        else:
            framed = self._draw_blueprint(display, full.width, full.height)
        self._display_size = framed.size

        from PIL import ImageTk
        
        self._display_photo = ImageTk.PhotoImage(framed)
        # ИСПРАВЛЕНО: раньше картинка всегда вставлялась в (0, 0) с
        # anchor="nw" — если видимая область canvas больше картинки
        # (обычный случай при небольшом zoom/маленьком изображении),
        # превью прилипало к левому верхнему углу вместо центра.
        # Центрируем вручную по текущему размеру canvas. Сразу после
        # создания/пересборки виджета winfo_width() может вернуть 1
        # (геометрия ещё не устаканилась) — в этом случае просто не
        # смещаем (fallback на размер картинки), корректная позиция
        # будет выставлена чуть позже через _on_canvas_resized.
        canvas_w = self.canvas.winfo_width()
        canvas_h = self.canvas.winfo_height()
        if canvas_w <= 1:
            canvas_w = framed.width
        if canvas_h <= 1:
            canvas_h = framed.height

        scroll_w = max(canvas_w, framed.width)
        scroll_h = max(canvas_h, framed.height)
        img_x = max(0, (scroll_w - framed.width) // 2)
        img_y = max(0, (scroll_h - framed.height) // 2)
        self._display_origin = (img_x, img_y)

        self.canvas.delete("all")
        self._canvas_img_id = self.canvas.create_image(
            img_x, img_y, anchor="nw", image=self._display_photo
        )
        self.canvas.configure(scrollregion=(0, 0, scroll_w, scroll_h))

        # Пересчитать видимость скроллбаров.
        self.after(50, self._sync_scrollbars)

    def _sync_scrollbars(self):
        """
        Показать/скрыть vbar/hbar по размеру картинки vs canvas.
        Скроллбар виден только когда реально есть что скроллить.
        """
        if not self._display_size or self._display_size[0] <= 1:
            return

        try:
            canvas_w = self.canvas.winfo_width()
            canvas_h = self.canvas.winfo_height()
        except Exception:
            return

        if canvas_w <= 1 or canvas_h <= 1:
            return

        disp_w, disp_h = self._display_size
        need_h = disp_w > canvas_w + 2
        need_v = disp_h > canvas_h + 2

        if need_h and not self._hbar_visible:
            self.hbar.grid()
            self._hbar_visible = True
        elif not need_h and self._hbar_visible:
            self.hbar.grid_remove()
            self._hbar_visible = False

        if need_v and not self._vbar_visible:
            self.vbar.grid()
            self._vbar_visible = True
        elif not need_v and self._vbar_visible:
            self.vbar.grid_remove()
            self._vbar_visible = False
            
    def _on_canvas_resized(self):
        self._recenter_image()
        self._sync_scrollbars()

    def _recenter_image(self):
        """
        Пересчитывает позицию уже нарисованной картинки при изменении
        размеров canvas (без пересоздания PhotoImage — дёшево).
        """
        if self._canvas_img_id is None or not self._display_size:
            return
        try:
            canvas_w = self.canvas.winfo_width()
            canvas_h = self.canvas.winfo_height()
        except Exception:
            return
        if canvas_w <= 1 or canvas_h <= 1:
            return

        disp_w, disp_h = self._display_size
        scroll_w = max(canvas_w, disp_w)
        scroll_h = max(canvas_h, disp_h)
        x = max(0, (scroll_w - disp_w) // 2)
        y = max(0, (scroll_h - disp_h) // 2)

        self.canvas.coords(self._canvas_img_id, x, y)
        self._display_origin = (x, y)
        self.canvas.configure(scrollregion=(0, 0, scroll_w, scroll_h))
        
    def _draw_blueprint(self, img, real_w, real_h):
        is_dark = ctk.get_appearance_mode() == "Dark"
        bg_color = "#1a1a1a" if is_dark else "#e5e5e5"
        line_color = "#555555" if is_dark else "#888888"
        text_color = "#aaaaaa" if is_dark else "#444444"

        pad = 45
        cw = img.width + pad * 2
        ch = img.height + pad * 2

        canvas = Image.new("RGBA", (cw, ch), bg_color)
        canvas.alpha_composite(img, (pad, pad))
        d = ImageDraw.Draw(canvas)

        x1, y1 = pad, pad
        x2, y2 = pad + img.width, pad + img.height

        d.rectangle([x1, y1, x2, y2], outline=line_color, width=1)
        d.line([x1, 25, x2, 25], fill=line_color, width=1)
        d.line([x1, 20, x1, 30], fill=line_color, width=1)
        d.line([x2, 20, x2, 30], fill=line_color, width=1)
        d.line([25, y1, 25, y2], fill=line_color, width=1)
        d.line([20, y1, 30, y1], fill=line_color, width=1)
        d.line([20, y2, 30, y2], fill=line_color, width=1)

        try:
            font = ImageFont.truetype("arial.ttf", 11)
        except Exception:
            font = ImageFont.load_default()

        w_text = f"{real_w} px"
        w_box = d.textbbox((0, 0), w_text, font=font)
        d.text(((x1 + x2 - (w_box[2] - w_box[0])) / 2, 10),
               w_text, fill=text_color, font=font)

        h_text = f"{real_h} px"
        h_box = d.textbbox((0, 0), h_text, font=font)
        d.text((2, (y1 + y2 - (h_box[3] - h_box[1])) / 2),
               h_text, fill=text_color, font=font)

        return canvas
