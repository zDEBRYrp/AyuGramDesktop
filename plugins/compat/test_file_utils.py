import tempfile
import unittest
from pathlib import Path

import file_utils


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
		with self.assertRaisesRegex(NotImplementedError, "desktop file-open"):
			controller.register(controller.FileInfo("txt", lambda args: None))


if __name__ == "__main__":
	unittest.main()
