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
from client_utils import get_media_data_controller
from org.telegram.ui.Components import BackupImageView, LayoutHelper, UItem
from com.exteragram.messenger.plugins.models import CustomSetting
from extera_utils.classes import Base as ProxyBase, java_subclass, joverride
from ui.settings import Custom, SimpleSettingFactory

@java_subclass(LinearLayout)
class AdvancedCell(ProxyBase):
    def on_post_init(self, context):
        self.addView(TextView(context))
    def set_data(self, text, divider):
        self.getChildAt(0).setText(text)
    @joverride()
    def onMeasure(self, width_measure_spec, height_measure_spec):
        fixed_height = View.MeasureSpec.makeMeasureSpec(68, View.MeasureSpec.EXACTLY)
        super().onMeasure(width_measure_spec, fixed_height)

def create_factory_view(context, list_view, current_account, class_guid, resources_provider):
    layout = LinearLayout(context)
    layout.addView(TextView(context))
    image = BackupImageView(context)
    image.setRoundRadius(45)
    layout.addView(image, LayoutHelper.createLinear(90, 90, Gravity.CENTER))
    return layout

def bind_factory_view(view, item, divider, adapter, list_view):
    view.getChildAt(0).setText(item.text)
    get_media_data_controller().setPlaceholderImageByIndex(
        view.getChildAt(1), "StickerPack", 2, "100_100")

def factory_clicked(plugin, item, view):
    plugin.set_setting("factory_clicked", item.text)

factory = SimpleSettingFactory(create_factory_view, bind_factory_view,
    is_clickable=True, create_item=lambda plugin, setting, args: UItem("custom", args[0]),
    on_click=factory_clicked)

@java_subclass(CustomSetting.Factory)
class AdvancedFactory(ProxyBase):
    @joverride()
    def create(self, plugin, setting, args):
        return UItem("advanced", args[0])
    @joverride()
    def createView(self, context, list_view, current_account, class_guid, resources_provider):
        cell = AdvancedCell.new_instance(context)
        cell.requestLayout()
        cell.onMeasure(View.MeasureSpec.makeMeasureSpec(200, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(100, View.MeasureSpec.AT_MOST))
        return cell.java
    @joverride()
    def bindView(self, view, item, divider, adapter, list_view):
        AdvancedCell.from_java(view).set_data(item.text, divider)
        return True
    @joverride()
    def onClick(self, plugin, item, view):
        plugin.set_setting("advanced_clicked", item.text)

advanced_factory = AdvancedFactory.new_java_instance()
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
        return [Custom(view=layout), Custom(item=UItem.asShadow("Example shadow")),
            factory("Factory argument"),
            Custom(factory=advanced_factory, factory_args=("Advanced argument",))]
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
		self.assertEqual(rows[2]["custom_kind"], "factory")
		self.assertTrue(rows[2]["factory_clickable"])
		self.assertEqual(rows[2]["view"]["children"][0]["text"], "Factory argument")
		self.assertEqual(rows[2]["view"]["children"][1]["type"], "image_view")
		self.assertEqual(rows[2]["view"]["children"][1]["image_token"],
			["StickerPack", 2, "100_100"])
		self.assertEqual(rows[3]["custom_kind"], "factory")
		self.assertEqual(rows[3]["view"]["type"], "linear_layout")
		self.assertEqual(rows[3]["view"]["children"][0]["text"], "Advanced argument")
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
		result = dispatch(self.runtime, {"op": "custom_setting_view_action",
			"id": "custom_view", "row_index": 2, "view_path": [],
			"action": "factory_click"})
		self.assertEqual(result, {"invoked": True})
		self.assertEqual(self.runtime._plugins["custom_view"][0].get_setting(
			"factory_clicked"), "Factory argument")
		result = dispatch(self.runtime, {"op": "custom_setting_view_action",
			"id": "custom_view", "row_index": 3, "view_path": [],
			"action": "factory_click"})
		self.assertEqual(result, {"invoked": True})
		self.assertEqual(self.runtime._plugins["custom_view"][0].get_setting(
			"advanced_clicked"), "Advanced argument")

	def test_custom_view_action_rejects_bad_path_and_target(self):
		with self.assertRaisesRegex(IndexError, "out of range"):
			self.runtime.invoke_custom_setting_view_action(
				"custom_view", 0, [2], "click")
		with self.assertRaisesRegex(ValueError, "Unknown custom setting"):
			self.runtime.invoke_custom_setting_view_action(
				"custom_view", 0, [], "long_click")


if __name__ == "__main__":
	unittest.main()
