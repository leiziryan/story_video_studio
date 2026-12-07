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
        self.assertIn("PlayResX=1080", result)
        self.assertIn("PlayResY=1920", result)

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
                "play_res_x": 720,
                "play_res_y": 1280,
            },
        )
        self.assertIn("FontSize=36", result)
        self.assertIn("Outline=2", result)
        self.assertIn("MarginV=100", result)
        self.assertIn("PlayResX=720", result)
        self.assertIn("PlayResY=1280", result)

    def test_legacy_font_alignment_and_margin_cannot_break_layout(self):
        result = subtitle_filter(
            Path("build/subtitles.srt"),
            {"font_size": 64, "alignment": 5, "margin_v": 900},
        )
        self.assertIn("FontSize=36", result)
        self.assertIn("Alignment=2", result)
        self.assertIn("MarginV=180", result)
        self.assertIn("PlayResX=1080", result)
        self.assertIn("PlayResY=1920", result)
        self.assertNotIn("FontSize=64", result)
        self.assertNotIn("Alignment=5", result)
        self.assertNotIn("MarginV=900", result)


if __name__ == "__main__":
    unittest.main()
