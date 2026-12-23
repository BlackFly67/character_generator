import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from config import Settings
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
