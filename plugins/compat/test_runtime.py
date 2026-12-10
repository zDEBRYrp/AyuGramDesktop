import tempfile
import unittest
from pathlib import Path

from runtime import PluginRuntime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.runtime = PluginRuntime()

    def tearDown(self):
        self.runtime.close()
        self.directory.cleanup()

    def plugin(self, name, body):
        path = self.root / (name + ".plugin")
        path.write_text(
            'from base_plugin import BasePlugin, HookResult, HookStrategy\n'
            f'__id__ = {name!r}\n__name__ = {name!r}\n' + body,
            encoding="utf-8",
        )
        return path

    def test_registered_hook_and_settings(self):
        path = self.plugin("hello", '''
class Hello(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        if params.message.startswith('.hello '):
            params.message = self.get_setting('template', 'Hello, {name}!').format(name=params.message[7:])
            return HookResult(strategy=HookStrategy.MODIFY, params=params)
        return HookResult()
''')
        self.runtime.load(path, {"template": "Hi, {name}!"})
        self.assertEqual(self.runtime.send_message(0, ".hello Alice"),
                         {"cancelled": False, "message": "Hi, Alice!"})
        self.assertEqual(self.runtime.send_message(0, "ordinary"),
                         {"cancelled": False, "message": "ordinary"})
        self.runtime.unload("hello")
        self.assertEqual(self.runtime.send_message(0, ".hello Alice")["message"], ".hello Alice")

    def test_order_and_final(self):
        first = self.plugin("first", '''
class First(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook(priority=10)
    def on_send_message_hook(self, account, params):
        params.message += '1'
        return HookResult(strategy=HookStrategy.MODIFY_FINAL, params=params)
''')
        second = self.plugin("second", '''
class Second(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook(priority=0)
    def on_send_message_hook(self, account, params):
        params.message += '2'
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''')
        self.runtime.load(second)
        self.runtime.load(first)
        self.assertEqual(self.runtime.send_message(5, "x")["message"], "x1")

    def test_cancel_and_invalid_hook(self):
        path = self.plugin("cancel", '''
class Cancel(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        return HookResult(strategy=HookStrategy.CANCEL)
''')
        self.runtime.load(path)
        self.assertTrue(self.runtime.send_message(0, "x")["cancelled"])
        with self.assertRaises(ValueError):
            self.runtime.load(path)
        self.runtime.unload("cancel")
        invalid = self.plugin("invalid", '''
class Invalid(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params): return None
''')
        self.runtime.load(invalid)
        with self.assertRaises(TypeError):
            self.runtime.send_message(0, "x")


if __name__ == "__main__":
    unittest.main()
