import unittest

from desktop_effects import collect_effects
from ui.bulletin import BulletinHelper


class BulletinCompatibilityTests(unittest.TestCase):
	def _effect(self, call):
		with collect_effects() as effects:
			self.assertTrue(call())
		self.assertEqual(len(effects), 1)
		return effects[0]

	def test_two_line_bulletin_keeps_both_messages(self):
		effect = self._effect(lambda: BulletinHelper.show_two_line(
			"Download complete", "File saved", 123))
		self.assertEqual(effect["text"], "Download complete\nFile saved")

	def test_clipboard_and_link_bulletins(self):
		effect = self._effect(BulletinHelper.show_copied_to_clipboard)
		self.assertEqual(effect["text"], "Text copied to clipboard")
		effect = self._effect(lambda: BulletinHelper.show_link_copied(True))
		self.assertEqual(effect["text"], "Private link copied")

	def test_saved_file_bulletins_validate_amount(self):
		effect = self._effect(lambda: BulletinHelper.show_file_saved_to_gallery(True))
		self.assertEqual(effect["text"], "Video saved to gallery")
		with self.assertRaises(ValueError):
			BulletinHelper.show_file_saved_to_downloads(amount=0)

	def test_sdk_duration_constants(self):
		self.assertEqual(BulletinHelper.DURATION_SHORT, 1500)
		self.assertEqual(BulletinHelper.DURATION_LONG, 2750)
		self.assertEqual(BulletinHelper.DURATION_PROLONG, 5000)


if __name__ == "__main__":
	unittest.main()
