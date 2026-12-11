import tempfile
import unittest
from pathlib import Path

from generate_tl_event_names import generate


class TlEventNameTests(unittest.TestCase):
    def test_checked_in_constructor_map_matches_api_tl(self):
        root = Path(__file__).resolve().parents[2]
        api_tl = root / "Telegram" / "SourceFiles" / "mtproto" / "scheme" / "api.tl"
        checked_header = root / "Telegram" / "SourceFiles" / "ayu" / "plugins" / "plugin_event_names.h"
        checked_cpp = root / "Telegram" / "SourceFiles" / "ayu" / "plugins" / "plugin_event_names.cpp"
        with tempfile.TemporaryDirectory() as directory:
            generated_header = Path(directory) / "plugin_event_names.h"
            generated_cpp = Path(directory) / "plugin_event_names.cpp"
            entries = generate(api_tl, generated_header, generated_cpp)
            self.assertEqual(len(entries["Update"]), 182)
            self.assertEqual(len(entries["Updates"]), 7)
            self.assertEqual(generated_header.read_text(encoding="utf-8"),
                checked_header.read_text(encoding="utf-8"))
            self.assertEqual(generated_cpp.read_text(encoding="utf-8"),
                checked_cpp.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
