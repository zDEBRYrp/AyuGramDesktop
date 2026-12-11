import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class WorkerTests(unittest.TestCase):
    def test_build_bundles_android_view_runtime_dependency(self):
        root = Path(__file__).resolve().parents[2]
        cmake = (root / "Telegram" / "CMakeLists.txt").read_text(
            encoding="utf-8")
        bridge = (root / "plugins" / "compat" / "android_telegram.py").read_text(
            encoding="utf-8")
        self.assertIn("from android_views import", bridge)
        self.assertIn('"${ayu_plugin_worker_dir}/android_views.py"', cmake)
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "compat"
            for relative in re.findall(
                    r'\$\{ayu_plugin_worker_dir\}/([^"\s]+\.py)', cmake):
                source = root / "plugins" / "compat" / relative
                destination = bundle / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
            result = subprocess.run([sys.executable, str(bundle / "worker.py")],
                input='{"request_id":1,"op":"shutdown"}\n',
                text=True, capture_output=True, timeout=10, check=True,
                cwd=bundle)
            response = json.loads(result.stdout)
            self.assertTrue(response["ok"], response)

    def test_account_context_is_available_before_plugin_load(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "account_context.plugin"
            path.write_text('''
from base_plugin import BasePlugin
from client_utils import get_contacts_controller, get_user_config
from ui.bulletin import BulletinHelper
__id__ = "account_context"
__name__ = "Account context"
class AccountContext(BasePlugin):
    def on_plugin_load(self):
        contact = get_contacts_controller().contacts.get(0)
        user = get_contacts_controller().contactsDict.get(contact.user_id)
        BulletinHelper.show_info(
            f"{get_user_config().getCurrentUser().username}:"
            f"{user.user_id}:{get_contacts_controller().contactsLoaded}")
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "set_selected_account", "account": 5},
                {"request_id": 2, "op": "set_account_context", "account": 5,
                    "context": {"self_user_id": 500.0,
                        "self_user": {"id": 500, "username": "my_account"},
                        "contacts_loaded": True,
                        "contacts": [{"user_id": 94, "mutual": True}],
                        "contact_users": [{"id": 94, "first_name": "Contact",
                            "last_name": "User", "username": "contact",
                            "bot": False, "access_hash": "123"}]}},
                {"request_id": 3, "op": "load", "path": str(path)},
                {"request_id": 4, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                input="".join(json.dumps(item) + "\n" for item in requests),
                text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(all(response["ok"] for response in responses), responses)
            self.assertEqual(responses[1]["result"], True)
            self.assertEqual(responses[2]["effects"], [{
                "type": "bulletin", "text": "my_account:94:True",
                "kind": "info", "duration": 2500}])

    def test_global_notification_round_trips_through_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "account_event.plugin"
            path.write_text('''
from base_plugin import BasePlugin
from android_telegram import NotificationCenter, NotificationCenterDelegate
from client_utils import get_selected_account
from ui.bulletin import BulletinHelper
__id__ = "account_event"
__name__ = "Account event"
class Delegate(NotificationCenterDelegate):
    def didReceivedNotification(self, notification_id, account, *args):
        BulletinHelper.show_info(f"{account}:{get_selected_account()}")
class AccountEvent(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate()
        NotificationCenter.getGlobalInstance().addObserver(
            self.delegate, NotificationCenter.activeAccountChanged)
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "set_selected_account", "account": 3},
                {"request_id": 2, "op": "load", "path": str(path)},
                {"request_id": 3, "op": "notification_event",
                    "name": "activeAccountChanged", "account": 3,
                    "global": True},
                {"request_id": 4, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                input="".join(json.dumps(item) + "\n" for item in requests),
                text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(all(response["ok"] for response in responses), responses)
            self.assertEqual(responses[2]["result"], 1)
            self.assertEqual(responses[2]["effects"], [{
                "type": "bulletin", "text": "-1:3",
                "kind": "info", "duration": 2500}])

    def test_media_hook_paths_round_trip_through_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "media_hook.plugin"
            path.write_text('''
from base_plugin import BasePlugin, MethodHook
from hook_utils import find_class
__id__ = "media_hook"
__name__ = "Media hook"
class RewritePath(MethodHook):
    def before_hooked_method(self, param):
        param.args[0] = param.args[0] + ".clean"
class MediaHook(BasePlugin):
    def on_plugin_load(self):
        self.hook_all_methods(
            find_class("org.telegram.messenger.SendMessagesHelper"),
            "prepareSendingPhoto", RewritePath())
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "set_selected_account", "account": 2},
                {"request_id": 2, "op": "load", "path": str(path)},
                {"request_id": 3, "op": "prepare_media_paths", "account": 2,
                    "method": "prepareSendingPhoto", "paths": ["photo.jpg"]},
                {"request_id": 4, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                input="".join(json.dumps(item) + "\n" for item in requests),
                text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(all(response["ok"] for response in responses), responses)
            self.assertEqual(responses[2]["result"], {
                "paths": ["photo.jpg.clean"]})

    def test_browser_url_hook_round_trips_through_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "browser_hook.plugin"
            path.write_text('''
from base_plugin import BasePlugin, MethodHook
from hook_utils import find_class
__id__ = "browser_hook"
__name__ = "Browser hook"
class RewriteUrl(MethodHook):
    def before_hooked_method(self, param):
        param.args[0] = param.args[0].replace("utm_source=", "source=")
class BrowserHook(BasePlugin):
    def on_plugin_load(self):
        self.hook_all_methods(
            find_class("org.telegram.messenger.browser.Browser"),
            "openUrl", RewriteUrl())
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "set_selected_account", "account": 2},
                {"request_id": 2, "op": "load", "path": str(path)},
                {"request_id": 3, "op": "open_browser_url",
                    "url": "https://example.test/?utm_source=app"},
                {"request_id": 4, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                input="".join(json.dumps(item) + "\n" for item in requests),
                text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(all(response["ok"] for response in responses), responses)
            self.assertEqual(responses[2]["result"], {
                "cancelled": False,
                "url": "https://example.test/?source=app"})

    def test_connection_state_event_updates_sdk_shim_before_notification(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connection_state.plugin"
            path.write_text('''
from base_plugin import BasePlugin
from org.telegram.messenger import NotificationCenter, NotificationCenterDelegate
from org.telegram.tgnet import ConnectionsManager
from ui.bulletin import BulletinHelper
__id__ = "connection_state"
__name__ = "Connection state"
class Delegate(NotificationCenterDelegate):
    def didReceivedNotification(self, notification_id, account, *args):
        state = ConnectionsManager.getInstance(account).getConnectionState()
        BulletinHelper.show_info(f"{notification_id}:{account}:{args}:{state}")
class ConnectionState(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate()
        NotificationCenter.getInstance(4).addObserver(
            self.delegate, NotificationCenter.didUpdateConnectionState)
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "set_selected_account", "account": 4},
                {"request_id": 2, "op": "load", "path": str(path)},
                {"request_id": 3, "op": "connection_state_changed",
                    "account": 4, "state": 3},
                {"request_id": 4, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                input="".join(json.dumps(item) + "\n" for item in requests),
                text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(all(response["ok"] for response in responses), responses)
            self.assertEqual(responses[2]["result"], 1)
            self.assertEqual(responses[2]["effects"], [{
                "type": "bulletin", "text": "137:4:():3",
                "kind": "info", "duration": 2500}])

    def test_file_controller_open_event_round_trips_through_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "handler.plugin"
            path.write_text('''
from base_plugin import BasePlugin
from file_utils import FilesController
__id__ = "file_bridge"
__name__ = "File bridge"
class FileBridge(BasePlugin):
    def on_plugin_load(self):
        FilesController.register(FilesController.FileInfo("txt", self.opened))
    def opened(self, args):
        self.set_setting("opened", [args.file_name, args.file.getAbsolutePath()])
''', encoding="utf-8")
            file_path = Path(directory) / "sample.txt"
            file_path.write_text("hello", encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "load", "path": str(path)},
                {"request_id": 2, "op": "open_file", "path": str(file_path),
                    "place": "unknown"},
                {"request_id": 3, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                input="".join(json.dumps(item) + "\n" for item in requests),
                text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(responses[0]["ok"])
            self.assertEqual(responses[1]["result"], {
                "handled": True, "plugin_id": "file_bridge", "extension": "txt"})

    def test_client_utils_send_text_becomes_account_bound_host_effect(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "send_text.plugin"
            path.write_text('''
from base_plugin import BasePlugin, HookResult
from client_utils import send_message
__id__ = "send_text"
__name__ = "Send text"
class SendText(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        if params.message == ".send":
            send_message({"peer": -42, "message": "**hello**",
                "replyToMsg": 99}, parse_mode="Markdown", account=account)
        return HookResult()
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "load", "path": str(path)},
                {"request_id": 2, "op": "send_message", "account": 4, "message": ".send"},
                {"request_id": 3, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                input="".join(json.dumps(item) + "\n" for item in requests),
                text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(responses[0]["ok"])
            self.assertTrue(responses[1]["ok"], responses[1])
            self.assertEqual(responses[1]["effects"], [{
                "type": "send_message", "account": 4, "peer": -42,
                "text": "hello", "entities": [
                    {"type": "tag_set", "offset": 0, "length": 5,
                        "tags": [{"type": "bold"}]}],
                "replyToMsg": 99, "notify": True}])

    def test_clipboard_helper_becomes_native_host_effect(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clipboard.plugin"
            path.write_text('''
from android_utils import copy_to_clipboard
from base_plugin import BasePlugin, HookResult
__id__ = "clipboard"
__name__ = "Clipboard"
class Clipboard(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        copy_to_clipboard(params.message)
        return HookResult()
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "load", "path": str(path)},
                {"request_id": 2, "op": "send_message", "account": 0, "message": "copied"},
                {"request_id": 3, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                                    input="".join(json.dumps(item) + "\n" for item in requests),
                                    text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(responses[0]["ok"])
            self.assertTrue(responses[1]["ok"], responses[1])
            self.assertEqual(responses[1]["effects"], [
                {"type": "clipboard", "text": "copied"},
                {"type": "bulletin", "text": "Text copied to clipboard",
                    "kind": "success", "duration": 2500}])

    def test_text_setting_action_round_trips_through_worker_protocol(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "action.plugin"
            path.write_text('''
from base_plugin import BasePlugin
from ui.settings import Text
__id__ = "action"
__name__ = "Action"
class Action(BasePlugin):
    def create_settings(self): return [Text(text="Run", on_click=self.clicked)]
    def clicked(self, view): self.set_setting("value", view is None)
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "load", "path": str(path)},
                {"request_id": 2, "op": "invoke_setting_action", "id": "action", "row_index": 0},
                {"request_id": 3, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                                    input="".join(json.dumps(item) + "\n" for item in requests),
                                    text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(responses[0]["ok"])
            self.assertEqual(responses[1]["result"], {"invoked": True})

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

    def test_registered_update_hook_round_trips_through_worker_protocol(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "updates.plugin"
            path.write_text('''
from base_plugin import BasePlugin, HookResult, HookStrategy
__id__ = "updates"
__name__ = "Updates"
class Updates(BasePlugin):
    def on_plugin_load(self): self.add_hook("TL_update", match_substring=True)
    def on_update_hook(self, update_name, account, update):
        update.plugin = self.id
        return HookResult(strategy=HookStrategy.MODIFY, update=update)
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "load", "path": str(path)},
                {"request_id": 2, "op": "plugin_hook", "kind": "update",
                 "event_name": "TL_updateNewMessage", "account": 2,
                 "payload": {"message": "hello"}},
                {"request_id": 3, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                                    input="".join(json.dumps(item) + "\n" for item in requests),
                                    text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(responses[0]["ok"])
            self.assertTrue(responses[1]["ok"], responses[1])
            delivered = responses[1]["result"]
            self.assertEqual(delivered["plugins"], ["updates"])
            self.assertEqual(delivered["update"]["plugin"], "updates")

    def test_plugin_menu_callback_round_trips_through_worker_protocol(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "menu.plugin"
            path.write_text('''
from base_plugin import BasePlugin, MenuItemData, MenuItemType
__id__ = "menu"
__name__ = "Menu"
class Menu(BasePlugin):
    def on_plugin_load(self):
        self.add_menu_item(MenuItemData(MenuItemType.CHAT_ACTION_MENU,
            "Inspect", self.on_click, item_id="inspect",
            condition="dialog_id == 42"))
    def on_click(self, context): return {"dialog_id": context["dialog_id"]}
''', encoding="utf-8")
            requests = [
                {"request_id": 1, "op": "load", "path": str(path)},
                {"request_id": 2, "op": "menu_items", "menu_type": "chat_action_menu",
                 "context": {"dialog_id": 41}},
                {"request_id": 3, "op": "invoke_menu_item", "plugin_id": "menu",
                 "item_id": "inspect", "context": {"dialog_id": 42}},
                {"request_id": 4, "op": "menu_items", "menu_type": "chat_action_menu",
                 "context": {"dialog_id": 42}},
                {"request_id": 5, "op": "shutdown"},
            ]
            worker = Path(__file__).with_name("worker.py")
            result = subprocess.run([sys.executable, str(worker)],
                                    input="".join(json.dumps(item) + "\n" for item in requests),
                                    text=True, capture_output=True, timeout=10, check=True)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertTrue(responses[0]["ok"])
            self.assertEqual(responses[1]["result"], [])
            self.assertEqual(responses[2]["result"], {
                "invoked": True, "result": {"dialog_id": 42}})
            self.assertEqual(responses[3]["result"][0]["text"], "Inspect")


if __name__ == "__main__":
    unittest.main()
