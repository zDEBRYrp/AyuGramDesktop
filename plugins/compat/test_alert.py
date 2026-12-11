import tempfile
import unittest
from pathlib import Path

from desktop_effects import collect_effects
from runtime import PluginRuntime
from worker import dispatch


class AlertDialogTests(unittest.TestCase):
	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.path = Path(self.temp.name) / "dialog.plugin"
		self.path.write_text('''
from base_plugin import BasePlugin
from ui.alert import AlertDialogBuilder
from ui.settings import Text
__id__ = "dialog"
__name__ = "Dialog"
class Dialog(BasePlugin):
    def create_settings(self):
        return [Text(text="Show", on_click=self.show_dialog),
            Text(text="Progress", on_click=self.show_progress),
            Text(text="Update", on_click=self.update_progress),
            Text(text="Button", on_click=self.update_button)]
    def show_dialog(self, view):
        self.builder = AlertDialogBuilder(None)
        self.builder.set_title("Title").set_message("Message")
        self.builder.set_message_text_view_clickable(True)
        self.builder.set_positive_button("OK", self.accepted)
        self.builder.set_negative_button("Cancel", self.cancelled)
        self.builder.make_button_red(AlertDialogBuilder.BUTTON_NEGATIVE)
        self.builder.set_on_cancel_listener(lambda builder: self.set_setting("cancel", True))
        self.builder.set_on_back_button_listener(lambda builder, which: self.set_setting("back", which))
        self.builder.set_on_dismiss_listener(lambda builder: self.set_setting("dismissed", True))
        self.builder.show()
    def show_progress(self, view):
        self.builder = AlertDialogBuilder(None, AlertDialogBuilder.ALERT_TYPE_LOADING)
        self.builder.set_title("Progress").set_message("Working")
        self.builder.set_progress(15)
        self.builder.set_on_cancel_listener(lambda builder: self.set_setting("progress_cancel", True))
        self.builder.show()
    def update_progress(self, view): self.builder.set_progress(64)
    def update_button(self, view):
        button = self.builder.get_button(AlertDialogBuilder.BUTTON_POSITIVE)
        self.set_setting("button_text", button.getText())
        button.setText("Continue")
        button.setEnabled(False)
        button.setTextColor(-65536)
    def accepted(self, builder, which): self.set_setting("choice", which)
    def cancelled(self, builder, which): self.set_setting("choice", which)
''', encoding="utf-8")
		self.runtime = PluginRuntime()
		self.runtime.load(self.path)

	def tearDown(self):
		self.runtime.close()
		self.temp.cleanup()

	def _show(self, row=0):
		with collect_effects() as effects:
			self.runtime.invoke_setting_action("dialog", row)
		self.assertEqual(len(effects), 1)
		return effects[0]

	def test_message_buttons_route_callback_and_dismiss_callbacks(self):
		effect = self._show()
		self.assertEqual(effect["type"], "alert_dialog")
		self.assertEqual(effect["title"], "Title")
		self.assertEqual(effect["message"], "Message")
		self.assertTrue(effect["message_text_clickable"])
		self.assertEqual([button["text"] for button in effect["buttons"]], ["OK", "Cancel"])
		self.assertEqual(effect["buttons"][1]["text_color"], 0xFFE53935)
		with collect_effects() as effects:
			dispatch(self.runtime, {"op": "alert_dialog_action",
				"dialog_id": effect["dialog_id"], "which": -1})
		self.assertEqual(self.runtime._plugins["dialog"][0].get_setting("choice"), -1)
		self.assertEqual(effects, [])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": False})
		plugin = self.runtime._plugins["dialog"][0]
		self.assertTrue(plugin.get_setting("dismissed"))
		self.assertIsNone(plugin.get_setting("cancel"))

	def test_cancel_routes_cancel_and_dismiss_listeners(self):
		effect = self._show()
		dispatch(self.runtime, {"op": "alert_dialog_action",
			"dialog_id": effect["dialog_id"], "which": -2})
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": True, "back": True})
		plugin = self.runtime._plugins["dialog"][0]
		self.assertEqual(plugin.get_setting("choice"), -2)
		self.assertTrue(plugin.get_setting("cancel"))
		self.assertEqual(plugin.get_setting("back"), -2)
		self.assertTrue(plugin.get_setting("dismissed"))

	def test_unloading_plugin_emits_dialog_dismiss_effect(self):
		self._show()
		with collect_effects() as effects:
			self.runtime.unload("dialog")
		self.assertEqual(effects[0]["type"], "dismiss_alert_dialog")

	def test_progress_dialog_updates_and_cancel_callbacks(self):
		effect = self._show(row=1)
		self.assertEqual(effect["progress_style"], 1)
		self.assertEqual(effect["progress"], 15)
		with collect_effects() as effects:
			self.runtime.invoke_setting_action("dialog", 2)
		self.assertEqual(effects, [{"type": "update_alert_progress",
			"dialog_id": effect["dialog_id"], "progress": 64}])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": True})
		self.assertTrue(self.runtime._plugins["dialog"][0]
			.get_setting("progress_cancel"))

	def test_message_dialog_rejects_progress_updates(self):
		from ui.alert import AlertDialogBuilder
		with self.assertRaises(RuntimeError):
			AlertDialogBuilder(None).set_progress(50)

	def test_message_button_handle_updates_qt_button_properties(self):
		dialog = self._show()
		with collect_effects() as effects:
			self.runtime.invoke_setting_action("dialog", 3)
		self.assertEqual(self.runtime._plugins["dialog"][0]
			.get_setting("button_text"), "OK")
		self.assertEqual(effects, [
			{"type": "update_alert_button", "dialog_id": dialog["dialog_id"],
				"which": -1, "text": "Continue"},
			{"type": "update_alert_button", "dialog_id": dialog["dialog_id"],
				"which": -1, "enabled": False},
			{"type": "update_alert_button", "dialog_id": dialog["dialog_id"],
				"which": -1, "text_color": 4294901760},
		])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": dialog["dialog_id"], "cancelled": False})
		plugin = self.runtime._plugins["dialog"][0]
		self.assertIsNone(plugin.builder.get_button(-1))

	def test_android_view_features_fail_with_explicit_compatibility_errors(self):
		from ui.alert import AlertDialogBuilder
		builder = AlertDialogBuilder(None)
		with self.assertRaisesRegex(NotImplementedError, "Android View"):
			builder.set_view(object())
		with self.assertRaisesRegex(NotImplementedError, "drawable resource IDs"):
			builder.set_items(["One"], icons=[123])
		for operation in (
			lambda: builder.set_top_image(1, 0),
			lambda: builder.set_top_drawable(object(), 0),
			lambda: builder.set_top_animation(1, 32, True, 0),
			lambda: builder.set_dim_enabled(False),
			lambda: builder.set_dialog_button_color_key(1),
			lambda: builder.set_blurred_background(True),
		):
			with self.subTest(operation=operation), self.assertRaises(NotImplementedError):
				operation()


if __name__ == "__main__":
	unittest.main()
