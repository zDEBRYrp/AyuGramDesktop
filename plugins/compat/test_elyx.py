import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from metadata import _parse_elyx_data, inspect_source
from runtime import PluginRuntime


class ElyxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.archive = self.root / "portable.elyx"

    def tearDown(self):
        self.temp.cleanup()

    def write_archive(self, extra=None):
        files = {
            "refmap.yaml": json.dumps({"metainfo": "metainfo.yaml", "main": "src/main.py"}),
            "metainfo.yaml": json.dumps({
                "__id__": "elyx_probe", "__name__": "Elyx Probe",
                "__version__": "1.2", "__requirements__": ["requests"],
            }),
            "src/main.py": '''
from base_plugin import BasePlugin, HookResult, HookStrategy
from .helper import SUFFIX
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        params.message += SUFFIX
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''',
            "src/helper.py": "SUFFIX = ' from elyx'\n",
        }
        if extra:
            files.update(extra)
        with zipfile.ZipFile(self.archive, "w", zipfile.ZIP_DEFLATED) as output:
            for name, value in files.items():
                output.writestr(name, value)

    def test_metadata_is_read_without_executing_main(self):
        marker = self.root / "executed"
        self.write_archive({
            "src/main.py": f"open({str(marker)!r}, 'w').close()\n",
        })
        result = inspect_source(self.archive)
        self.assertEqual(result.metadata["id"], "elyx_probe")
        self.assertEqual(result.metadata["requirements"], ["requests"])
        self.assertEqual(result.main_file, "src/main.py")
        self.assertFalse(marker.exists())

    def test_archive_plugin_runs_and_unloads_with_relative_imports(self):
        self.write_archive()
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive)
            self.assertEqual(runtime.send_message(0, "hello")["message"], "hello from elyx")
            extracted = runtime._extracts["elyx_probe"]
            self.assertTrue(extracted.joinpath("src", "main.py").is_file())
            runtime.unload("elyx_probe")
            self.assertFalse(extracted.exists())
        finally:
            runtime.close()

    def test_eaf_archive_is_inspected_loaded_and_unloaded(self):
        self.archive = self.root / "portable.eaf"
        self.write_archive()
        result = inspect_source(self.archive)
        self.assertEqual(result.metadata["id"], "elyx_probe")
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive)
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello from elyx")
            extracted = runtime._extracts["elyx_probe"]
            runtime.unload("elyx_probe")
            self.assertFalse(extracted.exists())
        finally:
            runtime.close()

    def test_archive_rejects_path_traversal(self):
        self.write_archive({"../escape.py": "x = 1\n"})
        with self.assertRaisesRegex(ValueError, "Unsafe Elyx archive path"):
            inspect_source(self.archive)

    def test_basic_yaml_metadata_without_pyyaml(self):
        with patch.dict("sys.modules", {"yaml": None}):
            parsed = _parse_elyx_data(
                b"__id__: yaml_probe\n__name__: YAML Probe\n__requirements__:\n  - requests\n",
                "metainfo.yaml",
            )
        self.assertEqual(parsed["__id__"], "yaml_probe")
        self.assertEqual(parsed["__requirements__"], ["requests"])


if __name__ == "__main__":
    unittest.main()
