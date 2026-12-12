import tempfile
import unittest
from pathlib import Path

from android_views import CheckBox, EditText, LinearLayout, ScrollView, TextView, View
from desktop_effects import collect_effects
from runtime import PluginRuntime
from worker import dispatch


class AlertDialogTests(unittest.TestCase):
	def test_android_view_group_child_access_and_order(self):
		from android_views import ViewGroup
		parent = ViewGroup()
		first, second = TextView(), TextView()
		parent.addView(first)
		parent.addView(second, 0)
		self.assertEqual(parent.getChildCount(), 2)
		self.assertIs(parent.getChildAt(0), second)
		self.assertIs(parent.getChildAt(1), first)
		self.assertIsNone(parent.getChildAt(2))
		self.assertEqual(parent.indexOfChild(first), 1)
		parent.bringChildToFront(second)
		self.assertEqual(parent.indexOfChild(second), 1)
		parent.removeViewAt(0)
		self.assertIs(parent.getChildAt(0), second)

	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.path = Path(self.temp.name) / "dialog.plugin"
		self.path.write_text('''
from base_plugin import BasePlugin
from ui.alert import AlertDialogBuilder
from ui.settings import Text
from java.chaquopy import dynamic_proxy
from java.util import ArrayList, HashSet, Scanner
from java.lang import Runnable, String as JavaString, Integer
from java.net import URL, HttpURLConnection
from java.io import File, FileOutputStream
from android.text import InputType, Html
from android.text.method import LinkMovementMethod
from android.content import ClipData, ClipboardManager, Context, Intent
from android.net import Uri
from android.graphics import Typeface
from android.content.res import ColorStateList
from android.util import TypedValue
from android.view import Gravity, View, ViewGroup
from android.widget import (CheckBox, CompoundButton, EditText, LinearLayout,
    ScrollView, TextView)
from org.telegram.ui.ActionBar import Theme
from org.telegram.messenger import MessageObject, R, Utilities
from com.exteragram.messenger.plugins.ui import PluginSettingsActivity
from com.exteragram.messenger.plugins import PluginsController
from client_utils import get_last_fragment
__id__ = "dialog"
__name__ = "Dialog"
class Dialog(BasePlugin):
    def create_settings(self):
        return [Text(text="Show", on_click=self.show_dialog),
            Text(text="Progress", on_click=self.show_progress),
            Text(text="Update", on_click=self.update_progress),
            Text(text="Button", on_click=self.update_button),
            Text(text="Custom View", on_click=self.show_custom_view)]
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
        self.builder.set_positive_button("Stop", self.progress_action)
        self.builder.set_items(["Pause"], self.progress_action)
        self.builder.set_on_cancel_listener(lambda builder: self.set_setting("progress_cancel", True))
        self.builder.show()
    def progress_action(self, builder, which): self.set_setting("progress_action", which)
    def update_progress(self, view): self.builder.set_progress(64)
    def update_button(self, view):
        button = self.builder.get_button(AlertDialogBuilder.BUTTON_POSITIVE)
        self.set_setting("button_text", button.getText())
        button.setText("Continue")
        button.setEnabled(False)
        button.setTextColor(-65536)
    def show_custom_view(self, view):
        activity = get_last_fragment().getParentActivity()
        margin = int(TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP, 8, activity.getResources().getDisplayMetrics()))
        self.form = ScrollView(activity)
        self.form_layout = LinearLayout(activity)
        self.form_layout.setOrientation(LinearLayout.VERTICAL)
        self.form_layout.setPadding(margin, margin, margin, margin)
        self.divider = View(activity)
        self.divider.setBackgroundColor(Theme.getColor(Theme.key_divider))
        self.form_layout.addView(self.divider)
        self.link = TextView(activity)
        self.link.setText("Set by replying")
        self.link.setTextColor(Theme.getColor(Theme.key_dialogTextLink))
        self.link.setLinkTextColor(Theme.getColor(Theme.key_dialogTextLink))
        self.link.setMovementMethod(LinkMovementMethod.getInstance())
        self.link.setLineSpacing(2, 1.2)
        self.link.setGravity(Gravity.CENTER)
        class Click(dynamic_proxy(View.OnClickListener)):
            def onClick(inner, clicked): self.set_setting("link_clicked", True)
        self.link.setOnClickListener(Click())
        self.form_layout.addView(self.link)
        self.input = EditText(activity)
        self.input.setHint("Destination")
        self.input.setHintTextColor(Theme.getColor(Theme.key_dialogTextGray3))
        self.input.setPadding(4, 2, 4, 2)
        params = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        params.setMargins(margin, 2, margin, 4)
        self.input.setLayoutParams(params)
        self.form_layout.addView(self.input)
        self.checkbox = CheckBox(activity)
        self.checkbox.setText("Enable topic")
        self.checkbox.setButtonTintList(ColorStateList(
            [[-16842912], [16842912]], [0xFF123456, 0xFFABCDEF]))
        self.topic = EditText(activity)
        self.topic.setVisibility(View.GONE)
        class Toggle(dynamic_proxy(CompoundButton.OnCheckedChangeListener)):
            def onCheckedChanged(inner, button, checked):
                self.topic.setVisibility(View.VISIBLE if checked else View.GONE)
        self.checkbox.setOnCheckedChangeListener(Toggle())
        self.form_layout.addView(self.checkbox)
        self.form_layout.addView(self.topic)
        self.form.addView(self.form_layout)
        self.builder = AlertDialogBuilder(activity)
        self.builder.set_title("Custom form").set_view(self.form)
        self.builder.set_positive_button("Save", self.accepted).show()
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
		self.assertEqual([(button["which"], button["text"], button["role"])
			for button in effect["buttons"]], [(-1, "Stop", "action"),
				(0, "Pause", "item")])
		with collect_effects() as effects:
			self.runtime.invoke_setting_action("dialog", 2)
		self.assertEqual(effects, [{"type": "update_alert_progress",
			"dialog_id": effect["dialog_id"], "progress": 64}])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": True})
		self.assertTrue(self.runtime._plugins["dialog"][0]
			.get_setting("progress_cancel"))

	def test_progress_dialog_buttons_and_items_route_callbacks(self):
		effect = self._show(row=1)
		dispatch(self.runtime, {"op": "alert_dialog_action",
			"dialog_id": effect["dialog_id"], "which": -1})
		plugin = self.runtime._plugins["dialog"][0]
		self.assertEqual(plugin.get_setting("progress_action"), -1)
		dispatch(self.runtime, {"op": "alert_dialog_action",
			"dialog_id": effect["dialog_id"], "which": 0})
		self.assertEqual(plugin.get_setting("progress_action"), 0)
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": False})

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

	def test_android_custom_view_serializes_and_routes_native_actions(self):
		self.runtime.set_selected_account(0)
		effect = self._show(row=4)
		self.assertEqual(effect["view"]["type"], "scroll_view")
		layout = effect["view"]["children"][0]
		self.assertEqual(layout["type"], "linear_layout")
		divider, link, edit, checkbox, topic = layout["children"]
		self.assertIsInstance(divider["background_color"], int)
		self.assertEqual((link["type"], link["text"]),
			("text_view", "Set by replying"))
		self.assertEqual(link["gravity"], 17)
		self.assertTrue(link["links_enabled"])
		self.assertEqual(link["line_spacing_extra"], 2.0)
		self.assertEqual(link["line_spacing_multiplier"], 1.2)
		self.assertEqual(link["link_text_color"], link["text_color"])
		self.assertEqual(edit["hint"], "Destination")
		self.assertIsInstance(edit["hint_color"], int)
		self.assertEqual(edit["padding"], [4, 2, 4, 2])
		self.assertEqual(topic["visibility"], 8)
		self.assertEqual(checkbox["button_tint"]["colors"],
			[0xFF123456, 0xFFABCDEF])
		plugin = self.runtime._plugins["dialog"][0]
		self.assertEqual(plugin.input.getText().toString(), "")
		with collect_effects() as effects:
			dispatch(self.runtime, {"op": "alert_dialog_view_action",
				"dialog_id": effect["dialog_id"], "view_id": edit["id"],
				"value": "@destination"})
		self.assertEqual(plugin.input.getText(), "@destination")
		self.assertEqual(effects, [])
		with collect_effects() as effects:
			dispatch(self.runtime, {"op": "alert_dialog_view_action",
				"dialog_id": effect["dialog_id"], "view_id": checkbox["id"],
				"value": True})
		self.assertTrue(plugin.checkbox.isChecked())
		self.assertEqual(plugin.topic.getVisibility(), 0)
		self.assertTrue(any(item["type"] == "update_alert_view"
			and item["view_id"] == topic["id"]
			and item["visibility"] == 0 for item in effects))
		dispatch(self.runtime, {"op": "alert_dialog_view_action",
			"dialog_id": effect["dialog_id"], "view_id": link["id"]})
		self.assertTrue(plugin.get_setting("link_clicked"))

	def test_android_view_features_fail_with_explicit_compatibility_errors(self):
		from ui.alert import AlertDialogBuilder
		builder = AlertDialogBuilder(None)
		self.assertIs(builder.set_view(TextView(None)), builder)
		with self.assertRaises(TypeError):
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
