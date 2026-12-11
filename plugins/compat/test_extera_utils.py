import tempfile
import unittest
from pathlib import Path

from extera_utils.get_caller import get_plugin_id
from extera_utils.metadata_parser import get_metadata


class ExteraUtilsTests(unittest.TestCase):
	def test_metadata_parser_returns_known_fields_without_execution(self):
		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / "sample.plugin"
			marker = Path(directory) / "executed"
			path.write_text(
				'__id__ = "sample"\n__name__ = "Sample"\n'
				f'open({str(marker)!r}, "w").close()\n', encoding="utf-8")
			self.assertEqual(get_metadata(path), {"id": "sample", "name": "Sample"})
			self.assertFalse(marker.exists())

	def test_get_plugin_id_for_plugin_callable(self):
		namespace = {}
		exec(compile("def callback(): pass", "ElyxPlugins/example/main.py", "exec"), namespace)
		prefix, plugin_id = get_plugin_id(namespace["callback"])
		self.assertEqual(plugin_id, "example")
		self.assertEqual(prefix, "[main.py:callback:1] ")


if __name__ == "__main__":
	unittest.main()
