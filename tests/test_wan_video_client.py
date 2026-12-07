import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from wan_video_client import DashScopeWanClient  # noqa: E402


class WanVideoClientTests(unittest.TestCase):
    def setUp(self):
        self.client = DashScopeWanClient(
            api_key="test-key",
            base_url="https://example.invalid/api/v1",
        )

    def test_async_header_is_only_sent_when_creating_task(self):
        cases = (
            ("POST", "enable"),
            ("GET", None),
        )
        for method, expected_async_header in cases:
            with self.subTest(method=method):
                response = MagicMock()
                response.__enter__.return_value.read.return_value = b"{}"
                with patch(
                    "wan_video_client.urllib.request.urlopen",
                    return_value=response,
                ) as urlopen:
                    self.client._request_json(method, "/test")

                request = urlopen.call_args.args[0]
                self.assertEqual(
                    request.get_header("X-dashscope-async"),
                    expected_async_header,
                )


if __name__ == "__main__":
    unittest.main()
