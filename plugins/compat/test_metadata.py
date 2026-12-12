import hashlib
import tempfile
import unittest
from pathlib import Path

from metadata import inspect_source


class MetadataTests(unittest.TestCase):
    def test_metadata_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.plugin"
            marker = Path(directory) / "executed"
            source = (
                'from base_plugin import BasePlugin\n'
                'import android.widget\n'
                '__id__ = "example"\n'
                '__name__ = "Example"\n'
                '__version__ = "1.0"\n'
                '__description__ = ("first " "second")\n'
                '__requirements__ = ["requests", "pillow"]\n'
                '__min_version__ = "12.0"\n'
                f'open({str(marker)!r}, "w").close()\n'
            ).encode()
            path.write_bytes(source)
            result = inspect_source(path)
            self.assertFalse(marker.exists())
            self.assertEqual(result.sha256, hashlib.sha256(source).hexdigest())
            self.assertEqual(result.metadata["description"], "first second")
            self.assertEqual(result.metadata["requirements"], ["requests", "pillow"])
            self.assertEqual(result.metadata["app_version"], ">=12.0")
            self.assertEqual(result.imports, ["android.widget", "base_plugin"])
            self.assertEqual(result.warnings, [])
            self.assertEqual(len(result.compatibility_warnings), 2)
            self.assertTrue(any("android.widget" in warning
                for warning in result.compatibility_warnings))
            self.assertTrue(any("Cannot verify __app_version__" in warning
                for warning in result.compatibility_warnings))

    def test_invalid_app_version_requirement_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad_app_version.plugin"
            path.write_text(
                '__id__ = "bad_app_version"\n__name__ = "Bad version"\n'
                '__app_version__ = "banana"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertTrue(any("Invalid __app_version__" in warning
                for warning in result.compatibility_warnings))

    def test_android_class_lookups_are_reported_as_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "android_api.plugin"
            path.write_text(
                'from hook_utils import find_class\n'
                'MentionsAdapter = find_class("org.telegram.ui.Adapters.MentionsAdapter")\n',
                encoding="utf-8")
            result = inspect_source(path)
            self.assertEqual(len(result.compatibility_warnings), 1)
            self.assertIn("MentionsAdapter", result.compatibility_warnings[0])

    def test_bridged_exteragram_plugin_package_is_not_reported_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plugin_controller.plugin"
            path.write_text(
                'from com.exteragram.messenger.plugins import PluginsController, Plugin\n'
                '__id__ = "plugin_controller"\n__name__ = "Plugin Controller"\n',
                encoding="utf-8")
            self.assertEqual(inspect_source(path).compatibility_warnings, [])

    def test_plugin_settings_activity_import_reports_desktop_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plugin_activity.plugin"
            path.write_text(
                'from com.exteragram.messenger.plugins.ui import PluginSettingsActivity\n'
                '__id__ = "plugin_activity"\n__name__ = "Plugin Activity"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertEqual(len(warnings), 1)
            self.assertIn("PluginSettingsActivity", warnings[0])

    def test_sdk_requirement_is_reported_when_host_sdk_is_too_old(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "new_sdk.plugin"
            path.write_text(
                '__id__ = "new_sdk"\n__name__ = "New SDK"\n'
                '__sdk_version__ = ">=1.4.7.0"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertTrue(any("requires exteraGram SDK" in warning
                for warning in result.compatibility_warnings))

    def test_satisfied_sdk_requirement_has_no_compatibility_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "compatible_sdk.plugin"
            path.write_text(
                '__id__ = "compatible_sdk"\n__name__ = "Compatible SDK"\n'
                '__sdk_version__ = ">=1.4.6.5,<1.5"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertEqual(result.compatibility_warnings, [])

    def test_dynamic_metadata_is_not_executed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dynamic.py"
            path.write_text('__id__ = str("hello")\n__version__ = "1"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertNotIn("id", result.metadata)
            self.assertIn("Metadata __id__ is not a literal", result.warnings)
            self.assertIn("Plugin ID is missing", result.warnings)

    def test_version_is_optional(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "minimal.plugin"
            path.write_text('__id__ = "minimal"\n__name__ = "Minimal"\n', encoding="utf-8")
            self.assertEqual(inspect_source(path).warnings, [])

    def test_syntax_error_and_unsupported_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.plugin"
            path.write_text("class Broken(:\n", encoding="utf-8")
            with self.assertRaises(SyntaxError):
                inspect_source(path)
            with self.assertRaises(ValueError):
                inspect_source(path.with_suffix(".zip"))


if __name__ == "__main__":
    unittest.main()
