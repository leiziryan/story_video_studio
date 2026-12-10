import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import ProjectError  # noqa: E402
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

    def test_configured_font_size_80_is_passed_through(self):
        result = subtitle_filter(
            Path("build/subtitles.srt"),
            {"font_size": 80},
        )
        self.assertIn("FontSize=80", result)
        self.assertIn("Alignment=2", result)
        self.assertIn("PlayResX=1080", result)
        self.assertIn("PlayResY=1920", result)

    def test_margin_v_200_is_passed_through_without_clamping(self):
        result = subtitle_filter(
            Path("build/subtitles.srt"),
            {"font_size": 64, "alignment": 5, "margin_v": 200},
        )
        self.assertIn("FontSize=64", result)
        self.assertIn("Alignment=2", result)
        self.assertIn("MarginV=200", result)
        self.assertIn("PlayResX=1080", result)
        self.assertIn("PlayResY=1920", result)
        self.assertNotIn("Alignment=5", result)

    def test_margin_v_accepts_upper_limit(self):
        result = subtitle_filter(
            Path("build/subtitles.srt"),
            {"margin_v": 600},
        )
        self.assertIn("MarginV=600", result)

    def test_invalid_margin_v_values_are_rejected(self):
        for margin_v in (-1, 601, 100.5, "not-a-number"):
            with self.subTest(margin_v=margin_v):
                with self.assertRaises(ProjectError):
                    subtitle_filter(
                        Path("build/subtitles.srt"),
                        {"margin_v": margin_v},
                    )


if __name__ == "__main__":
    unittest.main()
