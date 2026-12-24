import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from config import Settings
from constants import FILENAME_TEMPLATES
from render.composer import CharSpec
from render.export import preview_basename
from utils import format_filename
from render import render_icons, render_text_characters, save_rle
from rle_tool import parse_header, png_to_rle, rle_to_png


class RleExportTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.settings.font_path = str(Path(__file__).resolve().parents[1] / "Sclate.otf")
        self.settings.filename_template = "{char}"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)

    def check_exports(self, paths, names):
        self.assertEqual([Path(p) for p in paths], [Path("output", n + ".png") for n in names])
        self.assertFalse(Path("output/bin").exists())
        for name in names:
            data = Path("output/rle", name + ".rle").read_bytes()
            with Image.open(Path("output", name + ".png")) as png:
                self.assertEqual(data, png_to_rle(png))
                decoded = rle_to_png(data)
                self.assertEqual(decoded.size, png.size)
                self.assertEqual(decoded.tobytes(), png.convert("RGBA").tobytes())

    def test_unicode_decimal_export(self):
        self.settings.create_rle = True
        self.settings.filename_template = "gM_{unicode_dec}"
        paths = render_text_characters(["A", "А", "7", "7"], self.settings)
        self.check_exports(paths, ["gM_65", "gM_1040", "gM_55", "gM_55_2"])

    def test_unicode_template(self):
        for text, expected in [("/", "47"), (":", "58"), (" ", "32"),
                               ("😀", "128512"), ("АБ", "1040_1041"), ("", "empty")]:
            with self.subTest(text=text):
                self.assertEqual(format_filename("{unicode_dec}", 32, 1, text), expected)
        self.assertEqual(format_filename("{font_size}_{index:02d}_{char}_{unicode_dec:05d}",
                                         32, 3, "Я"), "32_03_Я_01071")
        self.assertEqual(format_filename("U+{unicode_dec:04X}", 32, 3, "Я"), "U+042F")
        for template in ("", "{bad}", "{unicode_dec:invalid}"):
            self.assertEqual(format_filename(template, 32, 3, "Я"), "32_03_Я")

    def test_filename_fields(self):
        values = dict(font_path=self.settings.font_path, size=(48, 64))
        template = "{font_name}_{font_size}_{index0:02d}_{char_upper}_{char_lower}_{width}_{height}_{size}"
        self.assertEqual(format_filename(template, 32, 1, "Я", **values),
                         "Sclate_32_00_Я_я_48_64_48x64")
        template = "{unicode_hex}_{unicode_hex_lower}_{utf8_hex}"
        self.assertEqual(format_filename(template, 32, 2, "Я", **values), "042F_042f_D0AF")
        self.assertEqual(format_filename(template, 32, 2, "A😀", **values),
                         "0041_1F600_0041_1f600_41F09F9880")
        self.assertEqual(format_filename("{index0}_{unicode_hex}", 32, 3, "/"), "2_002F")
        for preset in FILENAME_TEMPLATES:
            with self.subTest(template=preset):
                if preset != FILENAME_TEMPLATES[0]:
                    self.assertNotEqual(format_filename(preset, 32, 1, "Я", **values), "32_01_Я")

    def test_size_and_duplicate_preview(self):
        self.settings.create_rle = True
        self.settings.filename_template = "{font_name}_{char_lower}_{size}"
        paths = render_text_characters(["A", "a"], self.settings)
        with Image.open(paths[1]) as image:
            size = image.size
        name = f"Sclate_a_{size[0]}x{size[1]}"
        self.check_exports(paths, [name, name + "_2"])
        specs = [CharSpec(text=ch, index=i) for i, ch in enumerate(["A", "a"], 1)]
        self.assertEqual(preview_basename(self.settings, specs, size), name + "_2")

    def test_icon_size_preview(self):
        self.settings.icon_mode = True
        self.settings.create_rle = True
        self.settings.filename_template = "{width}x{height}"
        names = ["wide.png", "tall.png", "wide2.png"]
        for name, size in zip(names, [(16, 8), (8, 16), (16, 8)]):
            Image.new("RGBA", size, "white").save(name)
        paths = render_icons(names, self.settings)
        specs = []
        for i, (path, name) in enumerate(zip(paths, names), 1):
            specs.append(CharSpec(icon_path=name, index=i))
            with Image.open(path) as image:
                self.assertEqual(preview_basename(self.settings, specs, image.size), Path(path).stem)
        self.assertTrue(Path(paths[-1]).stem.endswith("_2"))
        self.check_exports(paths, [Path(p).stem for p in paths])

    def test_text_with_duplicate_names(self):
        self.settings.create_rle = True
        paths = render_text_characters(["7", "7"], self.settings)
        self.check_exports(paths, ["7", "7_2"])

    def test_icon_with_unicode_name(self):
        self.settings.icon_mode = True
        self.settings.create_rle = True
        icon = Image.new("RGBA", (9, 5), (0, 0, 0, 0))
        icon.paste((255, 90, 20, 128), (1, 1, 8, 4))
        icon.save("луна.png")
        paths = render_icons(["луна.png"], self.settings)
        self.check_exports(paths, ["луна"])

    def test_png_only(self):
        paths = render_text_characters(["1"], self.settings)
        self.assertTrue(Path(paths[0]).is_file())
        self.assertFalse(Path("output/rle").exists())
        self.assertFalse(Path("output/bin").exists())

    def test_auto_format_preserves_rgba(self):
        for sign, size in [(9, (4, 4)), (10, (17, 1)), (14, (19, 1)), (5, (257, 1))]:
            with self.subTest(sign=sign):
                img = Image.new("RGBA", size)
                if sign == 14:
                    img.putdata([(x, x, x, 255) for x in range(19)])
                else:
                    img.putdata([(x % 256, x // 256, 42, x % 256)
                                 for x in range(img.width * img.height)])
                save_rle(img, "test.rle")
                data = Path("test.rle").read_bytes()
                header = parse_header(data)
                self.assertEqual(header["sign"], sign)
                self.assertEqual(header["packed"], sign != 5)
                self.assertEqual(rle_to_png(data).tobytes(), img.tobytes())

    def test_legacy_setting(self):
        self.settings.from_dict({"create_bin": True})
        self.assertTrue(self.settings.to_dict()["create_rle"])
        self.assertNotIn("create_bin", self.settings.to_dict())
        self.settings.from_dict({"create_bin": True, "create_rle": False})
        self.assertFalse(self.settings.create_rle)
