import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from render import subtitle_filter  # noqa: E402


class SubtitleStyleTests(unittest.TestCase):
    def test_default_subtitle_style_uses_compact_font(self):
        result = subtitle_filter(Path("build/subtitles.srt"), {})
        self.assertIn("FontSize=36", result)
        self.assertIn("Alignment=2", result)

    def test_configured_style_uses_safe_portrait_size(self):
        result = subtitle_filter(
            Path("build/subtitles.srt"),
            {
                "font_name": "PingFang SC",
                "font_size": 36,
                "outline": 2,
                "shadow": 0.5,
                "alignment": 2,
                "margin_l": 45,
                "margin_r": 45,
                "margin_v": 100,
                "primary_colour": "&H00FFFFFF",
                "outline_colour": "&H99000000",
            },
        )
        self.assertIn("FontSize=36", result)
        self.assertIn("Outline=2", result)
        self.assertIn("MarginV=100", result)

    def test_oversized_legacy_config_is_capped(self):
        result = subtitle_filter(Path("build/subtitles.srt"), {"font_size": 64})
        self.assertIn("FontSize=40", result)
        self.assertNotIn("FontSize=64", result)


if __name__ == "__main__":
    unittest.main()
