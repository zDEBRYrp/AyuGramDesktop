import json
import tempfile
import unittest
from pathlib import Path

from android_views import Gravity
from runtime import PluginRuntime
from worker import dispatch


class CustomSettingsTests(unittest.TestCase):
	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.path = Path(self.temp.name) / "custom_view.plugin"
		self.path.write_text('''
from android.view import Gravity, View
from android.widget import CheckBox, CompoundButton, LinearLayout, TextView
from base_plugin import BasePlugin
from org.telegram.ui.Components import LayoutHelper, UItem
from ui.settings import Custom
__id__ = "custom_view"
__name__ = "Custom View"
class CustomViewPlugin(BasePlugin):
    def create_settings(self):
        layout = LinearLayout()
        text = TextView()
        text.setText("Tap custom row")
        plugin = self
        class Click(View.OnClickListener):
            def onClick(inner, view): plugin.set_setting("clicked", True)
        text.setOnClickListener(Click())
        layout.addView(text, LayoutHelper.createLinear(
            LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
            Gravity.CENTER, 1, 2, 3, 4))
        toggle = CheckBox()
        class Toggle(CompoundButton.OnCheckedChangeListener):
            def onCheckedChanged(inner, button, checked):
                plugin.set_setting("enabled", checked)
        toggle.setOnCheckedChangeListener(Toggle())
        layout.addView(toggle)
        return [Custom(view=layout), Custom(item=UItem.asShadow("Example shadow"))]
''', encoding="utf-8")
		self.runtime = PluginRuntime()
		self.runtime.load(self.path)

	def tearDown(self):
		self.runtime.close()
		self.temp.cleanup()

	def test_custom_android_view_serializes_and_routes_click(self):
		rows = self.runtime.settings("custom_view")
		self.assertEqual(rows[0]["custom_kind"], "view")
		self.assertEqual(rows[0]["view"]["type"], "linear_layout")
		self.assertEqual(rows[0]["view"]["children"][0]["text"], "Tap custom row")
		self.assertEqual(rows[0]["view"]["children"][0]["layout"], {
			"width": -1, "height": -2, "margins": [1, 2, 3, 4],
			"weight": 0.0, "gravity": Gravity.CENTER})
		self.assertEqual(rows[0]["view"]["children"][1]["type"], "check_box")
		self.assertEqual(rows[1]["custom_kind"], "item")
		self.assertEqual(rows[1]["item"], {"kind": "shadow", "text": "Example shadow"})
		json.dumps(rows)
		result = dispatch(self.runtime, {"op": "custom_setting_view_action",
			"id": "custom_view", "row_index": 0, "view_path": [0],
			"action": "click"})
		self.assertEqual(result, {"invoked": True})
		self.assertTrue(self.runtime._plugins["custom_view"][0].get_setting("clicked"))
		result = dispatch(self.runtime, {"op": "custom_setting_view_action",
			"id": "custom_view", "row_index": 0, "view_path": [1],
			"action": "checked", "value": True})
		self.assertEqual(result, {"invoked": True})
		self.assertTrue(self.runtime._plugins["custom_view"][0].get_setting("enabled"))

	def test_custom_view_action_rejects_bad_path_and_target(self):
		with self.assertRaisesRegex(IndexError, "out of range"):
			self.runtime.invoke_custom_setting_view_action(
				"custom_view", 0, [2], "click")
		with self.assertRaisesRegex(ValueError, "Unknown custom setting"):
			self.runtime.invoke_custom_setting_view_action(
				"custom_view", 0, [], "long_click")


if __name__ == "__main__":
	unittest.main()
