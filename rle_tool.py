#!/usr/bin/env python3
# rle_tool.py
# Конвертер картинок Lua-циферблатов Xiaomi/Redmi: PNG <-> .rle (и несжатый .bin).
#
# Что такое .rle: это НЕ сжатый bin циферблата, а одна картинка со сжатием (RLE v20),
# которую Lua-скрипт циферблата читает из папки app/. Формат файла:
#   0      u8   sign: 9 = индекс на 16 цветов, 10 = индекс на 256 цветов, 14 = серая,
#               5 = ARGB (BGRA 32 бита, у N66 - 24 бита), 4 = RGB565
#   1..3   u24  (h << 13) | (w << 2)  (little-endian): ширина 11 бит, высота выше
#   4      E0 21 A5 5A  - признак сжатых данных (только для sign 9/10/14)
#   8      u32  (длина распакованных данных << 4) | 1
#   12...  поток RLE v20: байт c; c & 0x80 - c&0x7F байт подряд как есть,
#                         иначе - c повторов следующего байта
# Распакованные данные: sign 10 = палитра 256*BGRA (1024 байта) + w*h индексов;
#   sign 9 = палитра 16*BGRA (64 байта) + (w*h+1)//2 байт (старший полубайт первым);
#   sign 14 = w*h байт яркости.
# Для sign 5 (больше 256 цветов) данные не сжимаются: сразу после 4-байтового
# заголовка идут пиксели BGRA (или 24-бит: RGB565 LE + альфа - у N66).
#
# Использование:
#   rle_tool.py to-png  a.rle [b.rle|папка ...] [-o выход]   .rle -> .png
#   rle_tool.py to-rle  a.png [b.png|папка ...] [-o выход]   .png -> .rle
#       --bin    писать несжатый .bin (sign 5/4), как для файлов без .rle
#       --n66    24-битный ARGB (N66) вместо 32-битного
#       --sign N принудительно 9, 10 или 14 (иначе выбирается по содержимому)
#   rle_tool.py info    a.rle                                 показать заголовок
# Папка обрабатывается рекурсивно. Без -o результат кладётся рядом с исходником.
import argparse
import os
import struct
import sys
from pathlib import Path

from PIL import Image


# ---------------------------------------------------------------- RLE v20
def rle_encode(data: bytes) -> bytes:
    """Кодирование RLE v20 (то же, что делает редактор/упаковщик проекта)."""
    out = bytearray()
    i = 0
    n = len(data)

    def same3(p):
        return p + 3 <= n and data[p] == data[p + 1] == data[p + 2]

    while i < n:
        if i == n - 1:
            out += bytes((1, data[i]))
            break
        if data[i] == data[i + 1] and same3(i):
            c = 1
            while c < 0x7F and i + c < n and data[i + c] == data[i]:
                c += 1
            out += bytes((c, data[i]))
            i += c
        else:
            c = 1
            while c < 0x7F and i + c < n and not same3(i + c):
                c += 1
            out.append(c | 0x80)
            out += data[i:i + c]
            i += c
    return bytes(out)


def rle_decode(enc: bytes, length: int) -> bytes:
    out = bytearray(length)
    ip = op = 0
    while ip < len(enc) and op < length:
        c = enc[ip]
        ip += 1
        n = c & 0x7F
        if c & 0x80:
            n = min(n, length - op, len(enc) - ip)
            out[op:op + n] = enc[ip:ip + n]
            ip += n
            op += n
        else:
            if ip >= len(enc):
                break
            v = enc[ip]
            ip += 1
            n = min(n, length - op)
            out[op:op + n] = bytes((v,)) * n
            op += n
    return bytes(out)


# ---------------------------------------------------------------- пиксели
def _rgba(img: Image.Image):
    d = img.convert('RGBA').tobytes()
    return list(zip(d[0::4], d[1::4], d[2::4], d[3::4]))


def _is_gray(px):
    return all(a == 255 and r == g == b for r, g, b, a in px)


def _pack_index(px, count: int, offset: int, nibble: bool) -> bytes:
    """Индексный формат: палитра BGRA (count цветов) + индексы."""
    pal = {}
    pal_list = []
    idx = []
    out_pal = bytearray(offset)
    for r, g, b, a in px:
        key = (r, g, b, a)
        k = pal.get(key)
        if k is None:
            k = len(pal)
            if k < count:
                pal[key] = k
                pal_list.append(key)
                out_pal[k * 4:k * 4 + 4] = bytes((b, g, r, a))
            else:
                # палитра заполнена — берём ближайший цвет из палитры
                k = min(range(len(pal_list)),
                        key=lambda i: (pal_list[i][0] - r) ** 2 + (pal_list[i][1] - g) ** 2 +
                                      (pal_list[i][2] - b) ** 2 + (pal_list[i][3] - a) ** 2)
                pal[key] = k
        idx.append(k)
    if nibble:
        if len(idx) % 2:
            idx.append(0)
        body = bytes(((idx[i] & 15) << 4) | (idx[i + 1] & 15) for i in range(0, len(idx), 2))
    else:
        body = bytes(idx)
    return bytes(out_pal) + body


def _rgb565_to_rgb(lo: int, hi: int):
    r = hi & 0xF8
    g = ((hi & 7) << 5) | ((lo & 0xE0) >> 3)
    b = (lo & 0x1F) << 3
    return r | (r >> 5), g | (g >> 6), b | (b >> 5)


# ---------------------------------------------------------------- PNG -> RLE
def png_to_rle(img: Image.Image, as_bin: bool = False, n66: bool = False,
               force_sign: int = 0) -> bytes:
    w, h = img.size
    if w >= 2048 or h >= 1 << 11:
        raise ValueError(f'размер {w}x{h} не помещается в заголовок (ширина < 2048)')
    px = _rgba(img)
    colors = len(set(px))
    header = bytearray(4)

    def set_header(sign):
        header[0] = sign
        dim = (h << 13) | (w << 2)
        header[1:4] = dim.to_bytes(3, 'little')

    if as_bin:
        # несжатый вариант (файл без .rle): RGB565, если нет прозрачности, иначе ARGB
        has_alpha = any(p[3] != 255 for p in px)
        if not has_alpha:
            body = bytearray()
            for r, g, b, a in px:
                body += bytes((((g & 0x1C) << 3) | ((b & 0xF8) >> 3), (r & 0xF8) | ((g & 0xE0) >> 5)))
            set_header(4)
            return bytes(header) + bytes(body)
        force_sign = 5
        colors = 1 << 24  # без индексации
    sign = force_sign
    if not sign:
        if colors <= 256:
            if colors <= 16 and w % 2 == 0 and h % 2 == 0:
                sign = 9
            elif _is_gray(px):
                sign = 14
            else:
                sign = 10
        else:
            sign = 5
    if sign == 9:
        if colors > 16:
            px = _quantize_px(img, px, 16, Image.Quantize.MEDIANCUT)
        pix = _pack_index(px, 16, 64, True)
    elif sign == 10:
        if colors > 256:
            px = _quantize_px(img, px, 256, Image.Quantize.MAXCOVERAGE)
        pix = _pack_index(px, 256, 1024, False)
    elif sign == 14:
        pix = bytes(p[0] for p in px)
    elif sign == 5:
        body = bytearray()
        if n66:
            for r, g, b, a in px:
                body += bytes((((g & 0x1C) << 3) | ((b & 0xF8) >> 3), (r & 0xF8) | ((g & 0xE0) >> 5), a))
        else:
            for r, g, b, a in px:
                body += bytes((b, g, r, a))
        set_header(5)
        return bytes(header) + bytes(body)
    else:
        raise ValueError(f'неизвестный sign {sign}')
    enc = rle_encode(pix)
    set_header(sign)
    return bytes(header) + b'\xE0\x21\xA5\x5A' + struct.pack('<I', (len(pix) << 4) | 1) + enc


def _quantize_px(img: Image.Image, px, count: int, method):
    """Квантование в count цветов, чтобы картинка поместилась в индексную палитру."""
    if all(p[3] == 255 for p in px):
        q = img.convert('RGB').quantize(colors=count, method=method,
                                        dither=Image.Dither.NONE).convert('RGBA')
    else:
        q = img.convert('RGBA').quantize(colors=count, method=Image.Quantize.FASTOCTREE,
                                         dither=Image.Dither.NONE).convert('RGBA')
    return _rgba(q)


# ---------------------------------------------------------------- RLE -> PNG
def parse_header(data: bytes) -> dict:
    if len(data) < 4:
        raise ValueError('файл короче заголовка')
    sign = data[0]
    dim = int.from_bytes(data[1:4], 'little')
    return {'sign': sign, 'w': (dim >> 2) & 0x7FF, 'h': dim >> 13,
            'packed': data[4:8] == b'\xE0\x21\xA5\x5A'}


def rle_to_png(data: bytes) -> Image.Image:
    hd = parse_header(data)
    sign, w, h = hd['sign'], hd['w'], hd['h']
    if not w or not h:
        raise ValueError('нулевой размер в заголовке')
    if hd['packed']:
        info = struct.unpack_from('<I', data, 8)[0]
        raw_len, bpp = info >> 4, info & 15
        if bpp != 1:
            raise ValueError(f'сжатие с bpp={bpp} здесь не поддерживается (ожидается 1)')
        pix = rle_decode(data[12:], raw_len)
    else:
        pix = data[4:]
    im = Image.new('RGBA', (w, h))
    n = w * h
    if sign in (10, 16):
        need = 1024 + n
        pix = pix.ljust(need, b'\0')
        pal = [(pix[4 * k + 2], pix[4 * k + 1], pix[4 * k], pix[4 * k + 3]) for k in range(256)]
        im.putdata([pal[i] for i in pix[1024:1024 + n]])
    elif sign == 9:
        pix = pix.ljust(64 + (n + 1) // 2, b'\0')
        pal = [(pix[4 * k + 2], pix[4 * k + 1], pix[4 * k], pix[4 * k + 3]) for k in range(16)]
        out = []
        for i in range(n):
            v = pix[64 + i // 2]
            out.append(pal[(v >> 4) if i % 2 == 0 else (v & 15)])
        im.putdata(out)
    elif sign == 14:
        pix = pix.ljust(n, b'\0')
        im.putdata([(g, g, g, 255) for g in pix[:n]])
    elif sign == 5:
        if len(pix) >= n * 4:
            im.putdata([(pix[4 * i + 2], pix[4 * i + 1], pix[4 * i], pix[4 * i + 3]) for i in range(n)])
        elif len(pix) >= n * 3:  # 24 бита: RGB565 + альфа (N66)
            im.putdata([(*_rgb565_to_rgb(pix[3 * i], pix[3 * i + 1]), pix[3 * i + 2]) for i in range(n)])
        else:
            raise ValueError('sign 5: данных меньше, чем w*h*3')
    elif sign == 4:
        if len(pix) >= n * 3 + 8 and struct.unpack_from('<I', pix, 0)[0] == n * 3:
            pix = pix[8:]  # вариант RW5L: префикс 8 байт, RGB565 + альфа
            im.putdata([(*_rgb565_to_rgb(pix[3 * i], pix[3 * i + 1]), pix[3 * i + 2]) for i in range(n)])
        else:
            if len(pix) < n * 2:
                raise ValueError('sign 4: данных меньше, чем w*h*2')
            im.putdata([(*_rgb565_to_rgb(pix[2 * i], pix[2 * i + 1]), 255) for i in range(n)])
    else:
        raise ValueError(f'неизвестный sign {sign}')
    return im


# ---------------------------------------------------------------- CLI
def _collect(paths, suffixes):
    """[(файл, корень)]: для папки корень - она сама (чтобы сохранить подпапки при -o), иначе None."""
    files = []
    for p in map(Path, paths):
        if p.is_dir():
            files += [(f, p) for f in sorted(p.rglob('*')) if f.is_file() and f.suffix.lower() in suffixes]
        else:
            files.append((p, None))
    return files


def _target(src: Path, root, out, new_suffix: str, many: bool) -> Path:
    if out is None:
        return src.with_suffix(new_suffix)  # рядом с исходником
    out = Path(out)
    if root is not None:  # папка: структура подпапок сохраняется
        t = out / src.relative_to(root).with_suffix(new_suffix)
    elif many or out.is_dir() or not out.suffix:
        t = out / (src.stem + new_suffix)
    else:
        t = out
    t.parent.mkdir(parents=True, exist_ok=True)
    return t


def _to_png(f: Path, root, out, many: bool) -> None:
    im = rle_to_png(f.read_bytes())
    t = _target(f, root, out, '.png', many)
    im.save(t)
    print(f'{f} -> {t} ({im.width}x{im.height})')


def _to_rle(f: Path, root, out, many: bool, as_bin=False, n66=False, sign=0) -> None:
    data = png_to_rle(Image.open(f), as_bin, n66, sign)
    t = _target(f, root, out, '.bin' if as_bin else '.rle', many)
    t.write_bytes(data)
    print(f'{f} -> {t} ({len(data)} байт)')


def usage() -> None:
    print("rle_tool: PNG <-> .rle для Lua-циферблатов Xiaomi/Redmi")
    print("  rle_tool <файлы и папки...>   - автоматически: .png -> .rle, .rle/.bin -> .png (рядом с исходником)")
    print("  Можно перетащить файлы и папки (с подпапками) на программу.")
    print("  rle_tool to-png|to-rle|info <пути...> [-o папка] [--bin] [--n66] [--sign 9|10|14]")
    print("  -o: куда класть результат (структура подпапок сохраняется)")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        usage()
        return 0
    if argv[0] not in ('to-png', 'to-rle', 'info', '-h', '--help'):
        # режим перетаскивания: расширение решает, что делать; папки обходятся рекурсивно
        ok = bad = 0
        files = _collect(argv, {'.png', '.rle', '.bin'})
        if not files:
            print('Нет файлов .png/.rle/.bin:', ' '.join(argv))
            return 1
        for f, root in files:
            t = f.with_suffix('.rle' if f.suffix.lower() == '.png' else '.png')
            if t.exists():
                print(f'Пропуск {f}: {t.name} уже есть (перезаписать: to-png / to-rle)')  # не затираем оригинал
                continue
            try:
                if f.suffix.lower() == '.png':
                    _to_rle(f, root, None, True)
                else:
                    _to_png(f, root, None, True)
                ok += 1
            except (ValueError, struct.error, OSError) as e:
                bad += 1
                print(f'ОШИБКА {f}: {e}', file=sys.stderr)
        print(f'Готово: {ok}, ошибок: {bad}')
        return 1 if bad else 0
    ap = argparse.ArgumentParser(description='PNG <-> .rle для Lua-циферблатов Xiaomi/Redmi')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('to-png', 'to-rle', 'info'):
        s = sub.add_parser(name)
        s.add_argument('paths', nargs='+')
        if name != 'info':
            s.add_argument('-o', '--out')
        if name == 'to-rle':
            s.add_argument('--bin', action='store_true', help='несжатый .bin вместо .rle')
            s.add_argument('--n66', action='store_true', help='24-битный ARGB (N66)')
            s.add_argument('--sign', type=int, choices=(9, 10, 14), default=0)
    a = ap.parse_args(argv)
    ok = bad = 0
    if a.cmd == 'info':
        for f, _ in _collect(a.paths, {'.rle', '.bin'}):
            d = f.read_bytes()
            hd = parse_header(d)
            print(f'{f}: sign={hd["sign"]} {hd["w"]}x{hd["h"]} сжатие={"RLE v20" if hd["packed"] else "нет"}'
                  f' размер={len(d)}')
        return 0
    suffixes = {'.rle', '.bin'} if a.cmd == 'to-png' else {'.png'}
    files = _collect(a.paths, suffixes)
    for f, root in files:
        try:
            if a.cmd == 'to-png':
                _to_png(f, root, a.out, len(files) > 1)
            else:
                _to_rle(f, root, a.out, len(files) > 1, a.bin, a.n66, a.sign)
            ok += 1
        except (ValueError, struct.error, OSError) as e:
            bad += 1
            print(f'ОШИБКА {f}: {e}', file=sys.stderr)
    print(f'Готово: {ok}, ошибок: {bad}')
    return 1 if bad else 0


def _pause_if_standalone() -> None:
    """Файл перетащили на программу: окно консоли закрылось бы сразу, ждём Enter
    (только если консоль создана для нас)."""
    if os.name != 'nt':
        return
    try:
        import ctypes
        arr = (ctypes.c_uint * 4)()
        n = ctypes.windll.kernel32.GetConsoleProcessList(arr, 4)
        if n <= (1 if getattr(sys, 'frozen', False) else 2):
            input('\nНажмите Enter для выхода...')
    except Exception:
        pass


if __name__ == '__main__':
    code = 1
    try:
        code = main()
    except Exception as e:
        print(f'Ошибка: {type(e).__name__}: {e}')
    _pause_if_standalone()
    sys.exit(code)
