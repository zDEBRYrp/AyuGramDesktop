import tempfile
import unittest
from pathlib import Path

import file_utils
from runtime import PluginRuntime, _plugin_scope


class FileUtilsTests(unittest.TestCase):
	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		file_utils.configure(self.temp.name)

	def tearDown(self):
		self.temp.cleanup()

	def test_standard_directories_use_configured_persistent_root(self):
		self.assertEqual(Path(file_utils.get_plugins_dir()),
			Path(self.temp.name) / "plugins")
		self.assertEqual(Path(file_utils.get_cache_dir()),
			Path(self.temp.name) / "cache")
		self.assertTrue(file_utils.ensure_dir_exists(file_utils.get_plugins_dir()))
		self.assertTrue(Path(file_utils.get_plugins_dir()).is_dir())

	def test_text_and_binary_file_round_trips_and_delete(self):
		text_path = Path(file_utils.get_plugins_dir()) / "sample" / "state.txt"
		binary_path = text_path.with_suffix(".bin")
		self.assertTrue(file_utils.write_file(text_path, "Привет"))
		self.assertEqual(file_utils.read_file(text_path), "Привет")
		self.assertTrue(file_utils.write_file_bytes(binary_path, b"\x00\xff"))
		self.assertEqual(file_utils.read_file_bytes(binary_path), b"\x00\xff")
		self.assertTrue(file_utils.delete_file(text_path))
		self.assertFalse(file_utils.delete_file(text_path))

	def test_list_dir_filters_suffix_and_recursive_entries(self):
		root = Path(file_utils.get_files_dir())
		file_utils.write_file(root / "one.txt", "1")
		file_utils.write_file(root / "nested" / "two.TXT", "2")
		file_utils.write_file(root / "three.json", "{}")
		entries = file_utils.list_dir(root, recursive=True, extensions=["txt"])
		self.assertEqual({Path(item).name for item in entries}, {"one.txt", "two.TXT"})
		self.assertEqual(file_utils.list_dir(root, include_files=False,
			include_dirs=True), [str(root / "nested")])

	def test_file_controller_can_be_imported_but_rejects_android_dispatch(self):
		controller = file_utils.FilesController
		self.assertFalse(controller.SUPPORT_ICONS)
		self.assertEqual(controller.Place.ChatActivity, "chat_activity")

	def test_file_controller_dispatches_by_extension_and_place(self):
		root = Path(self.temp.name)
		plugin_path = root / "handler.plugin"
		plugin_path.write_text('''
from base_plugin import BasePlugin
from file_utils import FilesController
__id__ = "file_handler"
__name__ = "File handler"
class FileHandler(BasePlugin):
    def on_plugin_load(self):
        self.secret = FilesController.register(FilesController.FileInfo(
            ext="txt", on_click=self.on_file,
            whitelist_places=[FilesController.Place.ChatActivity]))
    def on_file(self, args):
        self.set_setting("opened", [args.place, args.file_name,
            args.file.getAbsolutePath(), args.message.getId()])
''', encoding="utf-8")
		file_path = root / "sample.txt"
		file_path.write_text("content", encoding="utf-8")
		runtime = PluginRuntime()
		try:
			runtime.load(plugin_path)
			self.assertEqual(runtime.open_file(file_path, "unknown"),
				{"handled": False})
			opened = runtime.open_file(file_path, "chat_activity", {
				"account": 2, "message": {"id": 71, "text": "file"}})
			self.assertEqual(opened["handled"], True)
			self.assertEqual(runtime._plugins["file_handler"][0].get_setting(
				"opened"), ["chat_activity", "sample.txt", str(file_path.resolve()), 71])
			duplicate = root / "duplicate.plugin"
			duplicate.write_text('''
from base_plugin import BasePlugin
from file_utils import FilesController
__id__ = "duplicate"
__name__ = "Duplicate"
class Duplicate(BasePlugin):
    def on_plugin_load(self):
        FilesController.register(FilesController.FileInfo("txt", lambda args: None))
''', encoding="utf-8")
			with self.assertRaises(file_utils.FilesController.ExtensionAlreadyRegistered):
				runtime.load(duplicate)
			runtime.unload("file_handler")
			runtime.load(duplicate)
			self.assertEqual(runtime.open_file(file_path)["handled"], True)
		finally:
			runtime.close()

	def test_legacy_base_plugin_file_hooks_use_sdk_secret_contract(self):
		root = Path(self.temp.name)
		plugin_path = root / "legacy_file.plugin"
		plugin_path.write_text('''
from base_plugin import BasePlugin
from file_utils import FilesController
__id__ = "legacy_file"
__name__ = "Legacy file"
class Plugin(BasePlugin):
    def on_plugin_load(self):
        info = FilesController.FileInfo("legacy", self.on_file)
        self.secret = self.add_file_hook(info)
        self.info = info
    def on_file(self, args):
        self.set_setting("opened", args.file_name)
''', encoding="utf-8")
		file_path = root / "note.legacy"
		file_path.write_text("x", encoding="utf-8")
		runtime = PluginRuntime()
		try:
			runtime.load(plugin_path)
			plugin = runtime._plugins["legacy_file"][0]
			self.assertTrue(runtime.open_file(file_path)["handled"])
			self.assertEqual(plugin.get_setting("opened"), "note.legacy")
			with _plugin_scope(plugin):
				self.assertTrue(plugin.remove_file_hook("legacy", plugin.secret))
			self.assertFalse(runtime.open_file(file_path)["handled"])
		finally:
			runtime.close()



if __name__ == "__main__":
	unittest.main()
