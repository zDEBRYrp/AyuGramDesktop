import tempfile
import unittest
from pathlib import Path

from intents import IntentsManager
from runtime import PluginRuntime
from worker import dispatch


class IntentBridgeTests(unittest.TestCase):
	def setUp(self):
		IntentsManager.clear()
		self.directory = tempfile.TemporaryDirectory()
		self.root = Path(self.directory.name)
		self.runtime = PluginRuntime()

	def tearDown(self):
		self.runtime.close()
		IntentsManager.clear()
		self.directory.cleanup()

	def load_plugin(self, source):
		path = self.root / "intent.plugin"
		path.write_text('''from base_plugin import BasePlugin
from intents import IntentsManager
__id__ = "intent_test"
__name__ = "Intent Test"
''' + source, encoding="utf-8")
		self.runtime.load(path)
		return self.runtime._plugins["intent_test"][0]

	def test_before_handler_receives_path_and_query_args_and_consumes_url(self):
		plugin = self.load_plugin('''
class Plugin(BasePlugin):
    def on_plugin_load(self):
        info = IntentsManager.HandlerInfo(
            callback=self.handle_url, scheme="tg", host="user", path="/{user_id}")
        self.handle = IntentsManager.new_global_before_handler(info)
    def handle_url(self, intent, scheme, host, user_id, ref):
        self.set_setting("received", [scheme, host, user_id, ref, intent.getFlags()])
        return True
''')
		self.assertTrue(dispatch(self.runtime, {"op": "has_intent_handlers"}))
		self.assertEqual(dispatch(self.runtime, {"op": "dispatch_intent",
			"url": "tg://user/42?ref=profile"}), {
			"handled": True, "matched": 1})
		self.assertEqual(plugin.get_setting("received"), ["tg", "user", "42", "profile", 0])

	def test_unhandled_url_falls_back_and_handlers_are_removed_on_unload(self):
		plugin = self.load_plugin('''
class Plugin(BasePlugin):
    def on_plugin_load(self):
        info = IntentsManager.HandlerInfo(callback=self.handle_url,
            scheme="tg", host="custom")
        self.handle = IntentsManager.new_global_before_handler(info)
    def handle_url(self, intent):
        return False
''')
		self.assertEqual(self.runtime.dispatch_intent("tg://custom/action")["handled"], False)
		self.assertEqual(self.runtime.dispatch_intent("tg://unmatched/action")["matched"], 0)
		self.runtime.unload(plugin.id)
		self.assertFalse(self.runtime.has_intent_handlers())

	def test_parse_matches_sdk_scheme_host_path_and_query_shape(self):
		self.assertEqual(IntentsManager.parse("tg://resolve/name?domain=example"), {
			"scheme": "tg", "host": "resolve", "path": "name",
			"query": "domain=example"})
		with self.assertRaises(ValueError):
			IntentsManager.parse("tg:/not-an-intent")

	def test_first_consuming_before_handler_stops_later_before_handlers(self):
		plugin = self.load_plugin('''
class Plugin(BasePlugin):
    def on_plugin_load(self):
        IntentsManager.new_global_before_handler(IntentsManager.HandlerInfo(
            callback=self.first, scheme="tg", host="target", priority=0))
        IntentsManager.new_global_before_handler(IntentsManager.HandlerInfo(
            callback=self.second, scheme="tg", host="target", priority=1))
    def first(self, intent):
        self.set_setting("first", True)
        return True
    def second(self, intent):
        self.set_setting("second", True)
''')
		self.assertTrue(self.runtime.dispatch_intent("tg://target/open")["handled"])
		self.assertTrue(plugin.get_setting("first"))
		self.assertFalse(plugin.get_setting("second", False))

	def test_legacy_base_plugin_intent_hook_api_dispatches_and_unhooks(self):
		plugin = self.load_plugin('''
from base_plugin import BasePlugin, IntentHookType
from intents import IntentsManager
class Plugin(BasePlugin):
    def on_plugin_load(self):
        info = IntentsManager.HandlerInfo(callback=self.on_link, scheme="tg", host="legacy")
        self.handle = self.add_intent_hook(IntentHookType.BEFORE, info)
    def on_link(self, intent):
        self.set_setting("legacy_url", intent.getDataString())
        return True
''')
		self.assertTrue(self.runtime.dispatch_intent("tg://legacy/open")["handled"])
		self.assertEqual(plugin.get_setting("legacy_url"), "tg://legacy/open")
		plugin.remove_intent_hook(plugin.handle)
		self.assertFalse(self.runtime.has_intent_handlers())



if __name__ == "__main__":
	unittest.main()
