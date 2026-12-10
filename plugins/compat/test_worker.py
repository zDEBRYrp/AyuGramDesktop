import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class WorkerTests(unittest.TestCase):
    def test_plugin_lifecycle_settings_and_hook_over_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "hello.plugin"
            path.write_text('''
from base_plugin import BasePlugin, HookResult, HookStrategy
from ui.settings import Header, Input, Text
__id__ = "hello"
__name__ = "Hello"
class Hello(BasePlugin):
    def on_plugin_load(self):
        print("plugin output")
        self.add_on_send_message_hook()
    def create_settings(self):
        return [Header(text="Hello"), Input(key="template", text="Template", default="Hello, {name}!"), Text(text="Help")]
    def on_send_message_hook(self, account, params):
        if params.message.startswith(".hello "):
            params.message = self.get_setting("template", "Hello, {name}!").format(name=params.message[7:])
            return HookResult(strategy=HookStrategy.MODIFY, params=params)
        return HookResult()
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "load", "path": str(path)},
                {"request_id": 2, "op": "settings", "id": "hello"},
                {"request_id": 3, "op": "set_setting", "id": "hello", "key": "template", "value": "Hi, {name}!"},
                {"request_id": 4, "op": "send_message", "account": 0, "message": ".hello Alice"},
                {"request_id": 5, "op": "set_setting", "id": "hello", "key": "template", "value": 4},
                {"request_id": 6, "op": "unload", "id": "hello"},
                {"request_id": 7, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                                    input="".join(json.dumps(item) + "\n" for item in requests),
                                    text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual([r["request_id"] for r in responses], list(range(1, 8)))
            self.assertTrue(responses[0]["ok"])
            self.assertEqual([row["type"] for row in responses[1]["result"]], ["header", "input", "text"])
            self.assertEqual(responses[2]["result"], {"template": "Hi, {name}!"})
            self.assertEqual(responses[3]["result"], {"cancelled": False, "message": "Hi, Alice!"})
            self.assertFalse(responses[4]["ok"])
            self.assertTrue(responses[5]["ok"])
            self.assertIn("plugin output", result.stderr)


if __name__ == "__main__":
    unittest.main()
