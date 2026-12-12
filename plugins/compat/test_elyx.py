import json
import py_compile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from metadata import _parse_elyx_data, inspect_source
from dependencies import normalize_requirements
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

    def test_requirements_string_keeps_pep508_version_ranges(self):
        self.write_archive({
            "metainfo.yaml": json.dumps({
                "__id__": "elyx_probe", "__name__": "Elyx Probe",
                "__requirements__": "tinydb>=4.8,<5, mpmath",
            })
        })
        inspection = inspect_source(self.archive)
        self.assertEqual(inspection.metadata["requirements"],
            "tinydb>=4.8,<5, mpmath")
        self.assertEqual(normalize_requirements(inspection.metadata["requirements"]),
            ["tinydb<5,>=4.8", "mpmath"])

    def test_archive_plugin_runs_and_unloads_with_relative_imports(self):
        self.write_archive()
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive, dependency_requirements=[])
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
            runtime.load(self.archive, dependency_requirements=[])
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello from elyx")
            extracted = runtime._extracts["elyx_probe"]
            runtime.unload("elyx_probe")
            self.assertFalse(extracted.exists())
        finally:
            runtime.close()

    def test_exteragram_elyx_engine_installs_and_updates_archive(self):
        from android_telegram import _DesktopFile, _DesktopPluginsController
        from registry import PluginRegistry
        from runtime import PluginRuntime

        plugins_dir = self.root / "managed-plugins"
        plugins_dir.mkdir()
        registry = PluginRegistry(self.root / "registry.json")
        runtime = PluginRuntime()
        from com.exteragram.messenger.plugins import PluginsController
        from elyxcore import ElyxEngine, ElyxPlugin
        controller = PluginsController.getInstance()
        original_plugins_dir = controller.pluginsDir
        controller._registry = registry
        controller.pluginsDir = _DesktopFile(str(plugins_dir))
        try:
            self.write_archive({
                "metainfo.yaml": json.dumps({
                    "__id__": "elyx_probe", "__name__": "Elyx Probe",
                    "__version__": "1",
                }),
            })
            completed = []
            errors = []
            plugin = ElyxPlugin(plzip=zipfile.ZipFile(self.archive, "r"),
                raise_errors=False)
            ElyxEngine.instance.load_from_archive(
                plugin, True, lambda: completed.append(True), errors.append)
            self.assertIsNone(plugin.plzip.fp)
            self.assertEqual(completed, [True], errors)
            self.assertEqual(errors, [])
            self.assertTrue(runtime.is_loaded("elyx_probe"))
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello from elyx")

            self.write_archive({
                "metainfo.yaml": json.dumps({
                    "__id__": "elyx_probe", "__name__": "Elyx Probe",
                    "__version__": "2",
                }),
                "src/helper.py": "SUFFIX = ' version two'\n",
            })
            plugin = ElyxPlugin(plzip=zipfile.ZipFile(self.archive, "r"),
                raise_errors=False)
            ElyxEngine.instance.load_from_archive(
                plugin, True, lambda: completed.append(True), errors.append)
            self.assertIsNone(plugin.plzip.fp)
            self.assertEqual(errors, [])
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello version two")
            self.assertEqual(registry.entries["elyx_probe"]["metadata"]["version"],
                "2")
        finally:
            runtime.close()
            controller.pluginsDir = original_plugins_dir

    def test_exteragram_elyx_engine_restores_archive_on_load_failure(self):
        from android_telegram import _DesktopFile, _DesktopPluginsController
        from registry import PluginRegistry
        from runtime import PluginRuntime

        plugins_dir = self.root / "managed-plugins"
        plugins_dir.mkdir()
        registry = PluginRegistry(self.root / "registry.json")
        runtime = PluginRuntime()
        from com.exteragram.messenger.plugins import PluginsController
        from elyxcore import ElyxEngine, ElyxPlugin
        controller = PluginsController.getInstance()
        original_plugins_dir = controller.pluginsDir
        controller._registry = registry
        controller.pluginsDir = _DesktopFile(str(plugins_dir))
        try:
            self.write_archive({
                "metainfo.yaml": json.dumps({
                    "__id__": "elyx_probe", "__name__": "Elyx Probe",
                }),
            })
            plugin = ElyxPlugin(plzip=zipfile.ZipFile(self.archive, "r"),
                raise_errors=False)
            ElyxEngine.instance.load_from_archive(plugin, True)
            self.assertIsNone(plugin.plzip.fp)
            installed = Path(registry.entries["elyx_probe"]["path"])
            old_archive = installed.read_bytes()
            old_sha = registry.entries["elyx_probe"]["sha256"]

            self.write_archive({
                "metainfo.yaml": json.dumps({
                    "__id__": "elyx_probe", "__name__": "Elyx Probe",
                }),
                "src/main.py": (
                    'from base_plugin import BasePlugin\n'
                    '__id__ = "elyx_probe"\n__name__ = "Elyx Probe"\n'
                    'class Probe(BasePlugin):\n'
                    '    def on_plugin_load(self): raise RuntimeError("rejected archive")\n'
                ),
            })
            failures = []
            plugin = ElyxPlugin(plzip=zipfile.ZipFile(self.archive, "r"),
                raise_errors=False)
            ElyxEngine.instance.load_from_archive(plugin, True, None, failures.append)
            self.assertIsNone(plugin.plzip.fp)
            self.assertTrue(failures)
            self.assertIn("rejected archive", failures[0])
            self.assertEqual(installed.read_bytes(), old_archive)
            self.assertEqual(registry.entries["elyx_probe"]["sha256"], old_sha)
            self.assertTrue(runtime.is_loaded("elyx_probe"))
        finally:
            runtime.close()
            controller.pluginsDir = original_plugins_dir

    def test_compiled_pyc_archive_runs_with_metadata_from_metainfo(self):
        source = self.root / "compiled_source.py"
        source.write_text('''
from base_plugin import BasePlugin, HookResult, HookStrategy
from .helper import SUFFIX
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        params.message += SUFFIX
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''', encoding="utf-8")
        helper = self.root / "helper.py"
        helper.write_text('SUFFIX = " compiled"\n', encoding="utf-8")
        bytecode = self.root / "main.pyc"
        helper_bytecode = self.root / "helper.pyc"
        py_compile.compile(str(source), cfile=str(bytecode), doraise=True)
        py_compile.compile(str(helper), cfile=str(helper_bytecode), doraise=True)
        self.archive = self.root / "compiled.eaf"
        with zipfile.ZipFile(self.archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("refmap.yml", json.dumps({
                "metainfo": "metainfo.yml", "main": "src/main.pyc"}))
            output.writestr("metainfo.yml", json.dumps({
                "id": "elyx_probe", "name": "Compiled Probe"}))
            output.write(bytecode, "src/main.pyc")
            output.write(helper_bytecode, "src/helper.pyc")
        inspection = inspect_source(self.archive)
        self.assertEqual(inspection.main_file, "src/main.pyc")
        self.assertIn("base_plugin", inspection.imports)
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive)
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello compiled")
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
