import tempfile
import unittest
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys

from runtime import PluginRuntime, _plugin_scope


class XposedCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.runtime = PluginRuntime(Path(self.temp.name) / "plugins")

    def tearDown(self):
        for plugin_id in tuple(self.runtime._plugins):
            self.runtime.unload(plugin_id)
        self.runtime.close()
        self.temp.cleanup()

    def _plugin(self, source):
        path = Path(self.temp.name) / "xposed_plugin.py"
        path.write_text('''__id__ = "xposed_test"
__name__ = "Xposed Test"
__version__ = "1"
''' + source, encoding="utf-8")
        self.runtime.load(path)
        return self.runtime._plugins["xposed_test"][0]

    def test_partial_hook_plugin_survives_android_only_targets(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_field, get_method
class PartialHooksDemo(BasePlugin):
    def on_plugin_load(self):
        user = "org.telegram.tgnet.TLRPC$User"
        locale = "org.telegram.messenger.LocaleController"
        self.handles = [
            self.hook_call_site(
                get_method("org.telegram.ui.Cells.DialogCell", "buildLayout"),
                get_method("org.telegram.messenger.UserObject", "getUserName", user),
                lambda chain: chain.proceed()),
            self.hook_field_read(
                get_method("org.telegram.ui.Cells.ChatMessageCell", "measureTime"),
                get_field("org.telegram.tgnet.TLRPC$Message", "views"),
                lambda chain: chain.proceed()),
            self.hook_string_constant(
                get_method(locale, "formatShortNumber", "int", "int[]"),
                "K", lambda chain: "к"),
            self.hook_return_value(
                get_method(locale, "formatUserStatus", "int", user,
                    "boolean[]", "boolean[]", "boolean[]"),
                lambda chain: chain.proceed()),
        ]
''')
        self.assertIn("xposed_test", self.runtime._plugins)
        self.assertEqual(plugin.handles, [None, None, None, None])

    @unittest.skipUnless(importlib.util.find_spec("PIL"),
        "Pillow is required for the Android Bitmap desktop adapter")
    def test_android_bitmap_desktop_adapter_rotates_and_strips_exif(self):
        from PIL import Image
        from unittest.mock import patch
        from android_telegram import jclass

        source = Path(self.temp.name) / "source.jpg"
        output = Path(self.temp.name) / "clean.jpg"
        image = Image.new("RGB", (2, 3), (30, 90, 180))
        exif = Image.Exif()
        exif[274] = 6
        image.save(source, exif=exif)

        bitmap_factory = jclass("android.graphics.BitmapFactory")
        bitmap = bitmap_factory.decodeFile(str(source))
        self.assertEqual(jclass("android.media.ExifInterface")(str(source))
            .getAttributeInt("Orientation", 1), 6)
        matrix = jclass("android.graphics.Matrix")()
        matrix.setRotate(90)
        bitmap_class = jclass("android.graphics.Bitmap")
        rotated = bitmap_class.createBitmap(bitmap, 0, 0,
            bitmap.getWidth(), bitmap.getHeight(), matrix, True)
        stream_class = jclass("java.io.FileOutputStream")
        stream = stream_class(str(output))
        compress_format = jclass("android.graphics.Bitmap$CompressFormat")
        self.assertEqual(compress_format.JPEG, bitmap_class.CompressFormat.JPEG)
        try:
            self.assertTrue(rotated.compress(
                compress_format.JPEG, 95, stream))
        finally:
            stream.close()
            bitmap.recycle()
            rotated.recycle()

        with Image.open(output) as cleaned:
            self.assertEqual(cleaned.size, (3, 2))
            self.assertEqual(cleaned.getexif().get(274), None)

        with patch("file_utils.get_cache_dir", return_value=self.temp.name):
            from org.telegram.messenger import ApplicationLoader
            cache = ApplicationLoader.applicationContext.getExternalCacheDir()
            self.assertTrue(cache.getAbsolutePath().startswith(self.temp.name))

    def test_xposed_method_hook_filters_arguments_and_unloads_cleanly(self):
        self.runtime  # Install the Android namespace before importing its class.
        ChatObject = sys.modules["org.telegram.messenger"].ChatObject

        self.assertFalse(ChatObject.isChannel(SimpleNamespace(is_channel=False)))
        plugin = self._plugin('''
from base_plugin import BasePlugin, MethodReplacement
from hook_utils import get_method
from org.telegram.messenger import ChatObject
class ForceChannel(MethodReplacement):
    def replace_hooked_method(self, param): return not param.args[0].is_channel
class Plugin(BasePlugin):
    def on_plugin_load(self):
        method = get_method(ChatObject, "isChannel")
        self.handle = self.hook_method(method, ForceChannel(), priority=5)
''')
        self.assertTrue(ChatObject.isChannel(SimpleNamespace(is_channel=False)))
        self.assertFalse(ChatObject.isChannel(SimpleNamespace(is_channel=True)))
        self.assertEqual(len(plugin._method_hook_handles), 1)
        self.runtime.unload("xposed_test")
        self.assertFalse(ChatObject.isChannel(SimpleNamespace(is_channel=False)))

    def test_java_class_adapter_installs_media_method_hooks(self):
        self.runtime
        plugin = self._plugin('''
from base_plugin import BasePlugin, MethodHook
from hook_utils import find_class
class RewritePath(MethodHook):
    def before_hooked_method(self, param):
        param.args[0] = param.args[0] + ".clean"
class Plugin(BasePlugin):
    def on_plugin_load(self):
        helper = find_class("org.telegram.messenger.SendMessagesHelper")
        self.handles = self.hook_all_methods(
            helper, "prepareSendingPhoto", RewritePath())
''')
        self.assertEqual(len(plugin.handles), 1)
        self.assertEqual(self.runtime.prepare_media_paths(
            ["photo.jpg"], "prepareSendingPhoto", 0),
            {"paths": ["photo.jpg.clean"]})
        self.runtime.unload("xposed_test")
        self.assertEqual(self.runtime.prepare_media_paths(
            ["photo.jpg"], "prepareSendingPhoto", 0),
            {"paths": ["photo.jpg"]})

    def test_media_path_hook_rejects_non_string_results(self):
        self.runtime
        self._plugin('''
from base_plugin import BasePlugin, MethodHook
from hook_utils import find_class
class InvalidPath(MethodHook):
    def before_hooked_method(self, param):
        param.args[0].set(0, 7)
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.hook_all_methods(
            find_class("org.telegram.messenger.SendMessagesHelper"),
            "prepareSendingMedia", InvalidPath())
''')
        with self.assertRaisesRegex(TypeError, "string paths"):
            self.runtime.prepare_media_paths(["photo.jpg"], account=0)

    def test_browser_url_hook_modifies_and_can_cancel_opening(self):
        self.runtime
        self._plugin('''
from base_plugin import BasePlugin, MethodHook
from hook_utils import find_class
class RewriteUrl(MethodHook):
    def before_hooked_method(self, param):
        param.args[0] = param.args[0].replace("utm_source=", "source=")
class Plugin(BasePlugin):
    def on_plugin_load(self):
        browser = find_class("org.telegram.messenger.browser.Browser")
        self.hook_all_methods(browser, "openUrl", RewriteUrl())
''')
        self.assertEqual(self.runtime.open_browser_url(
            "https://example.test/?utm_source=app"),
            {"cancelled": False, "url": "https://example.test/?source=app"})
        self.runtime.unload("xposed_test")
        self._plugin('''
from base_plugin import BasePlugin, MethodHook
from hook_utils import find_class
class CancelUrl(MethodHook):
    def before_hooked_method(self, param): param.setResult(None)
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.hook_all_methods(
            find_class("org.telegram.messenger.browser.Browser"),
            "openUrl", CancelUrl())
''')
        self.assertEqual(self.runtime.open_browser_url("https://example.test/"),
            {"cancelled": True, "url": "https://example.test/"})

    def test_replacement_and_manual_unhook(self):
        from org.telegram.messenger import ChatObject

        plugin = self._plugin('''
from base_plugin import BasePlugin, MethodReplacement
from hook_utils import get_method
from org.telegram.messenger import ChatObject
class AlwaysChannel(MethodReplacement):
    def replace_hooked_method(self, param): return True
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.handle = self.hook_method(get_method(ChatObject, "isChannel"), AlwaysChannel())
''')
        chat = SimpleNamespace(is_channel=False)
        self.assertTrue(ChatObject.isChannel(chat))
        self.assertTrue(plugin.unhook_method(plugin.handle))
        self.assertFalse(ChatObject.isChannel(chat))

    def test_constructor_reflection_instantiation_and_hook(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_constructor
from java import jclass

class Target:
    def __init__(self, value=None): self.value = value

class Plugin(BasePlugin):
    def on_plugin_load(self):
        no_arg = jclass("java.lang.StringBuilder").getClass().getDeclaredConstructor()
        typed = get_constructor(Target, "java.lang.String")
        self.set_setting("reflection", [no_arg.getParameterCount(),
            no_arg.getName(), no_arg.newInstance().toString(),
            typed.getParameterCount(), typed.getDeclaringClass() is Target,
            typed.newInstance("plain").value])
        self.handle = self.hook_method(typed,
            before=lambda param: param.args.__setitem__(0, param.args[0] + "!"))
        self.set_setting("hooked", typed.newInstance("value").value)
''')
        self.assertEqual(plugin.get_setting("reflection"), [
            0, "<init>", "", 1, True, "plain"])
        self.assertEqual(plugin.get_setting("hooked"), "value!")
        self.assertEqual(len(plugin._method_hook_handles), 1)
        module_name = self.runtime._plugins["xposed_test"][1]
        target_class = sys.modules[module_name].Target
        self.runtime.unload("xposed_test")
        from hook_utils import get_constructor
        self.assertEqual(get_constructor(target_class, "java.lang.String")
            .newInstance("plain").value, "plain")

    def test_return_value_partial_hook_runs_before_xposed_after_hooks(self):
        from org.telegram.messenger import ChatObject

        plugin = self._plugin('''
from base_plugin import BasePlugin, MethodHook
from hook_utils import get_method
from org.telegram.messenger import ChatObject
class Observe(MethodHook):
    def after_hooked_method(self, param):
        self.plugin.set_setting("after", param.getResult())
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.observer = Observe()
        self.observer.plugin = self
        self.hook_method(get_method(ChatObject, "isChannel"), self.observer)
        self.partial = self.hook_return_value(
            get_method(ChatObject, "isChannel"),
            lambda chain: chain.proceed(not chain.arg(0)), priority=2)
''')
        chat = SimpleNamespace(is_channel=False)
        self.assertTrue(ChatObject.isChannel(chat))
        self.assertTrue(plugin.get_setting("after"))
        self.assertTrue(plugin.unhook_partial(plugin.partial))
        self.assertFalse(ChatObject.isChannel(chat))
        self.assertEqual(len(plugin._partial_hook_handles), 0)

    def test_return_value_partial_hook_selects_return_occurrence(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_method
class Plugin(BasePlugin):
    def choose(self, first):
        if first:
            return 1
        return 2
    def on_plugin_load(self):
        self.partial = self.hook_return_value(
            get_method(Plugin, "choose"),
            lambda chain: chain.proceed() + 100, occurrence=1)
''')
        self.assertEqual(plugin.choose(True), 1)
        self.assertEqual(plugin.choose(False), 102)
        self.assertTrue(plugin.unhook_partial(plugin.partial))
        self.assertEqual(plugin.choose(False), 2)

    def test_call_site_partial_hook_is_scoped_to_caller_method(self):
        from org.telegram.messenger import ChatObject

        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_method
from org.telegram.messenger import ChatObject
class Plugin(BasePlugin):
    def invoke_channel_check(self, chat):
        return ChatObject.isChannel(chat)
    def on_plugin_load(self):
        self.partial = self.hook_call_site(
            get_method(Plugin, "invoke_channel_check"),
            get_method(ChatObject, "isChannel"),
            lambda chain: not chain.proceed())
''')
        chat = SimpleNamespace(is_channel=False)
        self.assertTrue(plugin.invoke_channel_check(chat))
        self.assertFalse(ChatObject.isChannel(chat))
        self.assertTrue(plugin.unhook_partial(plugin.partial))
        self.assertFalse(plugin.invoke_channel_check(chat))

    def test_call_site_occurrence_and_partial_chain_context(self):
        from org.telegram.messenger import ChatObject

        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_method
from org.telegram.messenger import ChatObject
class Plugin(BasePlugin):
    def invoke_twice(self, chat):
        return ChatObject.isChannel(chat), ChatObject.isChannel(chat)
    def on_plugin_load(self):
        self.partial = self.hook_call_site(
            get_method(Plugin, "invoke_twice"),
            get_method(ChatObject, "isChannel"),
            self.flip_second, occurrence=1)
    def flip_second(self, chain):
        self.set_setting("partial_context", [chain.caller is self,
            chain.this_object is None, chain.java is None,
            chain.arg(0).is_channel])
        return not chain.proceed()
''')
        chat = SimpleNamespace(is_channel=False)
        self.assertEqual(plugin.invoke_twice(chat), (False, True))
        self.assertEqual(plugin.get_setting("partial_context"),
            [True, True, True, False])
        self.assertTrue(plugin.unhook_partial(plugin.partial))
        self.assertEqual(plugin.invoke_twice(chat), (False, False))

    def test_partial_chain_can_throw_to_desktop_caller(self):
        from org.telegram.messenger import ChatObject

        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_method
from org.telegram.messenger import ChatObject
class Plugin(BasePlugin):
    def invoke(self, chat):
        return ChatObject.isChannel(chat)
    def on_plugin_load(self):
        self.hook_call_site(get_method(Plugin, "invoke"),
            get_method(ChatObject, "isChannel"),
            lambda chain: chain.throw_to_caller(ValueError("partial failure")))
''')
        with self.assertRaisesRegex(ValueError, "partial failure"):
            plugin.invoke(SimpleNamespace(is_channel=False))

    def test_field_read_and_write_partial_hooks_are_scoped_to_method(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_field, get_method
class Target:
    value: int
    def __init__(self):
        self.value = 5
    def read_value(self):
        return self.value
    def write_value(self, value):
        self.value = value
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.target = Target()
        field = get_field(Target, "value")
        self.read_hook = self.hook_field_read(
            get_method(Target, "read_value"), field,
            lambda chain: chain.proceed() * 2)
        self.write_hook = self.hook_field_write(
            get_method(Target, "write_value"), field,
            lambda chain: chain.proceed(min(chain.arg(0), 100)))
''')
        self.assertEqual(plugin.target.read_value(), 10)
        self.assertEqual(plugin.target.value, 5)
        plugin.target.write_value(150)
        self.assertEqual(plugin.target.value, 100)
        self.assertEqual(plugin.target.read_value(), 200)
        self.assertTrue(plugin.unhook_partial(plugin.read_hook))
        self.assertTrue(plugin.unhook_partial(plugin.write_hook))
        self.assertEqual(plugin.target.read_value(), 100)

    def test_field_read_occurrence_is_scoped_and_exposes_caller(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_field, get_method
class Target:
    value: int
    def __init__(self): self.value = 5
    def read_twice(self): return self.value + self.value
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.target = Target()
        self.partial = self.hook_field_read(
            get_method(Target, "read_twice"), get_field(Target, "value"),
            self.adjust, occurrence=1)
    def adjust(self, chain):
        self.set_setting("partial_caller", chain.caller is self.target)
        return chain.proceed() + 10
''')
        self.assertEqual(plugin.target.read_twice(), 20)
        self.assertTrue(plugin.get_setting("partial_caller"))
        self.assertEqual(plugin.target.value, 5)
        self.assertTrue(plugin.unhook_partial(plugin.partial))
        self.assertEqual(plugin.target.read_twice(), 10)

    def test_string_constant_partial_hook_and_unload_restore_source(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import get_method
class Plugin(BasePlugin):
    def format_count(self, count):
        return f"{count}K"
    def on_plugin_load(self):
        self.partial = self.hook_string_constant(
            get_method(Plugin, "format_count"), "K",
            lambda chain: chain.proceed("к"))
''')
        self.assertEqual(plugin.format_count(12), "12к")
        from xposed import MethodReference
        with self.assertRaisesRegex(LookupError, "occurrence 1 not found"):
            plugin.hook_string_constant(
                MethodReference(type(plugin), "format_count"),
                "K", lambda chain: chain.proceed("x"), occurrence=1)
        self.assertTrue(plugin.unhook_partial(plugin.partial))
        self.assertEqual(plugin.format_count(12), "12K")

    def test_hook_load_failure_restores_patched_method(self):
        from org.telegram.messenger import ChatObject

        path = Path(self.temp.name) / "broken_hook.py"
        path.write_text('''
__id__ = "broken_hook"
__name__ = "Broken Hook"
from base_plugin import BasePlugin, MethodReplacement
from hook_utils import get_method
from org.telegram.messenger import ChatObject
class AlwaysChannel(MethodReplacement):
    def replace_hooked_method(self, param): return True
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.hook_method(get_method(ChatObject, "isChannel"), AlwaysChannel())
        raise RuntimeError("fail after registering hook")
''', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "fail after registering hook"):
            self.runtime.load(path)
        self.assertFalse(ChatObject.isChannel(SimpleNamespace(is_channel=False)))

    def test_notification_center_observers_are_account_scoped_and_unloaded(self):
        from android_telegram import NotificationCenter

        plugin = self._plugin('''
from base_plugin import BasePlugin
from client_utils import NotificationCenterDelegate, get_notification_center
from org.telegram.messenger import NotificationCenter
class Delegate(NotificationCenterDelegate):
    def didReceivedNotification(self, notification_id, account, *args):
        self.plugin.set_setting("last", [notification_id, account, list(args)])
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate()
        self.delegate.plugin = self
        self.center = NotificationCenter.getInstance(4)
        self.center.addObserver(self.delegate, NotificationCenter.didUpdateConnectionState)
''')
        center = NotificationCenter.getInstance(4)
        center.postNotificationName(NotificationCenter.didUpdateConnectionState, "connected")
        self.assertEqual(plugin.get_setting("last"), [
            NotificationCenter.didUpdateConnectionState, 4, ["connected"]])
        self.runtime.unload("xposed_test")
        center.postNotificationName(NotificationCenter.didUpdateConnectionState, "disconnected")
        self.assertEqual(plugin.get_setting("last"), [
            NotificationCenter.didUpdateConnectionState, 4, ["connected"]])

    def test_notification_center_weak_observers_do_not_keep_delegates_alive(self):
        import gc
        import weakref
        from android_telegram import NotificationCenter

        plugin = self._plugin('''
from base_plugin import BasePlugin
from client_utils import NotificationCenterDelegate
from org.telegram.messenger import NotificationCenter
class Delegate(NotificationCenterDelegate):
    def didReceivedNotification(self, notification_id, account, *args):
        self.plugin.set_setting("received", self.plugin.get_setting("received", 0) + 1)
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate()
        self.delegate.plugin = self
        self.center = NotificationCenter.getInstance(4)
        self.center.addWeakObserver(self.delegate, NotificationCenter.contactsDidLoad)
        self.center.addWeakObserver(self.delegate, NotificationCenter.contactsDidLoad)
''')
        center = NotificationCenter.getInstance(4)
        delegate = plugin.delegate
        reference = weakref.ref(delegate)
        center.postNotificationName(NotificationCenter.contactsDidLoad)
        self.assertEqual(plugin.get_setting("received"), 1)
        plugin.delegate = None
        del delegate
        gc.collect()
        self.assertIsNone(reference())
        center.postNotificationName(NotificationCenter.contactsDidLoad)
        self.assertNotIn(NotificationCenter.contactsDidLoad, center._observers)

    def test_notification_center_observer_groups_route_and_remove_registrations(self):
        from android_telegram import NotificationCenter, NotificationCenterDelegate

        self.assertIs(NotificationCenter.NotificationCenterDelegate,
            NotificationCenterDelegate)
        group = NotificationCenter.getInstance(4).createObserversGroup(
            NotificationCenterDelegate())
        self.assertIsInstance(group, NotificationCenter.ObserversGroup)
        group.removeAllObservers()
        plugin = self._plugin('''
from base_plugin import BasePlugin
from client_utils import NotificationCenterDelegate
from org.telegram.messenger import NotificationCenter
class Delegate(NotificationCenterDelegate):
    def didReceivedNotification(self, notification_id, account, *args):
        events = self.plugin.get_setting("events", [])
        events.append([notification_id, account, list(args)])
        self.plugin.set_setting("events", events)
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate()
        self.delegate.plugin = self
        self.center = NotificationCenter.getInstance(4)
        self.group = (self.center.createObserversGroup(self.delegate)
            .add(NotificationCenter.contactsDidLoad)
            .addGlobal(NotificationCenter.activeAccountChanged))
''')
        center = NotificationCenter.getInstance(4)
        global_center = NotificationCenter.getGlobalInstance()
        center.postNotificationName(NotificationCenter.contactsDidLoad)
        global_center.postNotificationName(NotificationCenter.activeAccountChanged, 5)
        self.assertEqual(plugin.get_setting("events"), [
            [NotificationCenter.contactsDidLoad, 4, []],
            [NotificationCenter.activeAccountChanged, -1, [5]],
        ])
        plugin.group.removeAllObservers()
        center.postNotificationName(NotificationCenter.contactsDidLoad)
        global_center.postNotificationName(NotificationCenter.activeAccountChanged, 6)
        self.assertEqual(len(plugin.get_setting("events")), 2)

    def test_notification_center_group_releases_strong_delegate_on_plugin_unload(self):
        import gc
        import weakref
        from android_telegram import NotificationCenter

        plugin = self._plugin('''
from base_plugin import BasePlugin
from client_utils import NotificationCenterDelegate
from org.telegram.messenger import NotificationCenter
class Delegate(NotificationCenterDelegate):
    def didReceivedNotification(self, notification_id, account, *args):
        pass
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate()
        self.group = (NotificationCenter.getInstance(4)
            .createObserversGroup(self.delegate)
            .add(NotificationCenter.contactsDidLoad))
''')
        center = NotificationCenter.getInstance(4)
        delegate_ref = weakref.ref(plugin.delegate)
        plugin.delegate = None
        self.runtime.unload("xposed_test")
        gc.collect()
        self.assertIsNone(delegate_ref())
        center.postNotificationName(NotificationCenter.contactsDidLoad)
        self.assertNotIn(NotificationCenter.contactsDidLoad, center._observers)

    def test_notification_center_weak_group_does_not_retain_delegate_or_plugin(self):
        import gc
        import weakref
        from android_telegram import NotificationCenter

        plugin = self._plugin('''
from base_plugin import BasePlugin
from client_utils import NotificationCenterDelegate
from org.telegram.messenger import NotificationCenter
class Delegate(NotificationCenterDelegate):
    def didReceivedNotification(self, notification_id, account, *args):
        self.plugin.set_setting("received", True)
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate()
        self.delegate.plugin = self
        self.center = NotificationCenter.getInstance(4)
        self.group = (self.center.createWeakObserversGroup(self.delegate)
            .add(NotificationCenter.contactsDidLoad)
            .addGlobal(NotificationCenter.activeAccountChanged))
''')
        center = NotificationCenter.getInstance(4)
        global_center = NotificationCenter.getGlobalInstance()
        delegate_ref = weakref.ref(plugin.delegate)
        self.assertIsInstance(plugin.group.__plugin_owner__, weakref.ReferenceType)
        center.postNotificationName(NotificationCenter.contactsDidLoad)
        self.assertTrue(plugin.get_setting("received"))
        plugin.delegate = None
        gc.collect()
        self.assertIsNone(delegate_ref())
        center.postNotificationName(NotificationCenter.contactsDidLoad)
        global_center.postNotificationName(NotificationCenter.activeAccountChanged)
        self.assertNotIn(NotificationCenter.contactsDidLoad, center._observers)
        self.assertNotIn(NotificationCenter.activeAccountChanged,
            global_center._observers)
        self.runtime.unload("xposed_test")

    def test_notification_center_uses_sdk_ids_and_global_instance(self):
        from android_telegram import NotificationCenter, _NOTIFICATION_NAMES

        self.assertEqual(NotificationCenter.didReceiveNewMessages, 1)
        self.assertEqual(NotificationCenter.updateInterfaces, 3)
        self.assertEqual(NotificationCenter.closeChats, 5)
        self.assertEqual(NotificationCenter.messagesDidLoad, 15)
        self.assertEqual(NotificationCenter.userInfoDidLoad, 68)
        self.assertEqual(NotificationCenter.didUpdateConnectionState, 137)
        self.assertEqual(NotificationCenter.activeAccountChanged, 253)
        self.assertEqual(NotificationCenter.pushMessagesUpdated, 254)
        self.assertEqual(len(NotificationCenter._notification_ids) - 1, 368)
        self.assertEqual(NotificationCenter.pluginSettingsUnregistered, 359)
        self.assertEqual(NotificationCenter.exportStateChanged, 368)
        for expected, name in enumerate(_NOTIFICATION_NAMES, 1):
            self.assertEqual(getattr(NotificationCenter, name), expected, name)
        self.assertIs(NotificationCenter.getGlobalInstance(),
            NotificationCenter.getGlobalInstance())
        self.assertEqual(NotificationCenter.getGlobalInstance().account, -1)
        received = []

        class Delegate:
            def didReceivedNotification(self, notification_id, account, *args):
                received.append((notification_id, account, args))

        delegate = Delegate()
        center = NotificationCenter.getGlobalInstance()
        center.addObserver(delegate, NotificationCenter.pushMessagesUpdated)
        center.postNotificationName(NotificationCenter.pushMessagesUpdated, 7)
        self.assertEqual(received, [(NotificationCenter.pushMessagesUpdated, -1, (7,))])
        center.removeObserver(delegate)
        with self.assertRaises(ValueError):
            NotificationCenter.getInstance(-1)
        with self.assertRaisesRegex(ValueError, "Unknown Telegram NotificationCenter event"):
            NotificationCenter._id("notATelegramNotification")

    def test_android_messages_controller_and_client_helper_share_account_instance(self):
        from client_utils import (get_account_instance, get_messages_controller,
            get_user_config, peer_scope)
        from org.telegram.messenger import AccountInstance, MessagesController, UserConfig
        plugin = self._plugin('''
from base_plugin import BasePlugin
class Plugin(BasePlugin):
    pass
''')
        context = {
            "chat": {"id": 12, "title": "sample", "access_hash": 42},
            "user": {"id": 13, "username": "sample_user"},
            "self_user": {"id": 501, "username": "current_account"},
            "dialog": {"id": 12, "title": "sample dialog"},
            "self_user_id": 501.0,
        }
        with _plugin_scope(plugin, account=4), peer_scope(context):
            controller = MessagesController.getInstance(4)
            helper_controller = get_messages_controller(4)
            self.assertIs(controller, helper_controller)
            self.assertEqual(controller.account, 4)
            self.assertEqual(controller.getChat(12).access_hash, 42)
            self.assertEqual(controller.getUser(13).username, "sample_user")
            self.assertEqual(controller.getUserOrChat(13).username, "sample_user")
            self.assertEqual(controller.getUserOrChat(-12).access_hash, 42)
            for invalid_dialog_id in (0, True, "13", None):
                self.assertIsNone(controller.getUserOrChat(invalid_dialog_id))
            self.assertEqual(controller.getDialog(12).title, "sample dialog")
            config = UserConfig.getInstance(4)
            self.assertEqual(config.getClientUserId(), 501)
            self.assertEqual(config.getCurrentUser().username, "current_account")
            self.assertIs(get_user_config(4), config)
            account_instance = AccountInstance.getInstance(4)
            self.assertIs(get_account_instance(4), account_instance)
            self.assertIs(account_instance.getMessagesController(), controller)
            self.assertIs(account_instance.getUserConfig(), config)
            client = plugin.client(4)
            self.assertIs(client.get_account_instance(), account_instance)
            self.assertIs(client.get_messages_controller(), controller)
            self.assertIs(client.get_user_config(), config)
            self.assertIs(client.get_notification_center(),
                account_instance.getNotificationCenter())
            self.assertEqual(MessagesController.getInstance(5).account, 5)
            self.assertEqual(get_account_instance(5).account, 5)

    def test_explicit_account_adapters_do_not_reuse_another_accounts_peer(self):
        from client_utils import (get_account_instance, get_messages_controller,
            get_user_config, peer_scope)
        from android_telegram import DesktopFragment
        from org.telegram.messenger import (AccountInstance, MessagesController,
            UserConfig)
        plugin = self._plugin('''
from base_plugin import BasePlugin
class Plugin(BasePlugin):
    pass
''')
        context = {
            "chat": {"id": 12, "title": "sample"},
            "user": {"id": 13, "username": "sample_user"},
            "dialog_id": 12,
            "self_user_id": 13,
        }
        with _plugin_scope(plugin, account=4), peer_scope(context, account=4):
            controller = get_messages_controller(5)
            config = get_user_config(5)
            instance = get_account_instance(5)
            self.assertEqual(controller.account, 5)
            self.assertIs(controller, MessagesController.getInstance(5))
            self.assertEqual(config.account, 5)
            self.assertIs(config, UserConfig.getInstance(5))
            self.assertEqual(instance.account, 5)
            self.assertIs(instance, AccountInstance.getInstance(5))
            self.assertIsNone(controller.getChat(12))
            self.assertIsNone(controller.getUser(13))
            self.assertEqual(config.getClientUserId(), 0)
            self.assertIsNone(config.getCurrentUser())
            self.assertEqual(DesktopFragment.getInstance(5).getDialogId(), 0)

            own_controller = get_messages_controller(4)
            self.assertEqual(own_controller.getChat(12).title, "sample")
            self.assertEqual(get_user_config(4).getClientUserId(), 13)

            for invalid in (-1, True, "5"):
                with self.assertRaises(ValueError):
                    get_messages_controller(invalid)
                with self.assertRaises(ValueError):
                    get_user_config(invalid)

    def test_java_boolean_and_arraylist_adapters(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from java.lang import Boolean
from java.util import ArrayList
class Plugin(BasePlugin):
    def on_plugin_load(self):
        values = ArrayList()
        values.add(Boolean(False))
        values.add(Boolean(True))
        self.set_setting("values", [values[0].booleanValue(), bool(values[1])])
''')
        self.assertEqual(plugin.get_setting("values"), [False, True])

    def test_java_class_array_and_reflection_import_pattern(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from base_plugin import MethodHook, HookResult, HookStrategy
from hook_utils import find_class, jarray
from android_utils import run_on_ui_thread, log
from ui.bulletin import BulletinHelper
from ui.settings import Header, Switch, Input, Divider
from java import jclass
from java.lang import Boolean, CharSequence, Integer, Long, Object, StringBuilder
from java.util import ArrayList, Arrays, Collections, HashMap, HashSet, Locale
from org.telegram.messenger import ChatObject
class Plugin(BasePlugin):
    def on_plugin_load(self):
        string_class = find_class("java.lang.String").getClass()
        strings = jarray(string_class)(["one", "two"])
        values = ArrayList(Arrays.asList(strings))
        method = find_class("org.telegram.messenger.ChatObject").getClass().getDeclaredMethod("isChannel")
        method.setAccessible(True)
        language = Locale.getDefault().getLanguage()
        self.set_setting("java_compat", [
            strings.length, values.size(), values.get(0),
            method.invoke(None, type("Chat", (), {"is_channel": True})()),
            Integer.TYPE is int, Integer.MAX_VALUE,
            Long.TYPE is int, Boolean.TYPE is bool,
            language,
        ])
        mapping = HashMap()
        mapping.put("answer", 42)
        entries = mapping.entrySet().iterator()
        values = ArrayList(4)
        values.addAll(["two", "one"])
        Collections.sort(values)
        values = Collections.unmodifiableList(values)
        unique = HashSet()
        first_add = unique.add("item")
        second_add = unique.add("item")
        self.set_setting("java_collections", [
            mapping.size(), mapping.get("answer"), mapping.containsKey("answer"),
            entries.next().getValue(), list(mapping.keySet()),
            first_add, second_add, unique.size(), list(values),
        ])
        builder = StringBuilder("A")
        builder.append("B").append(None)
        java_object = Object()
        self.set_setting("java_basics", [
            CharSequence is str, java_object.equals(java_object),
            java_object.getClass().getName(), builder.toString(), builder.length(),
            find_class("java.lang.CharSequence") is not None,
        ])
''')
        values = plugin.get_setting("java_compat")
        self.assertEqual(values[:8], [2, 2, "one", True, True,
            (1 << 31) - 1, True, True])
        self.assertIsInstance(values[8], str)
        self.assertGreaterEqual(len(values[8]), 2)
        self.assertEqual(plugin.get_setting("java_collections"), [
            1, 42, True, 42, ["answer"], True, False, 1, ["one", "two"]])
        self.assertEqual(plugin.get_setting("java_basics"), [
            True, True, "android_telegram._JavaObject", "ABnull", 6, True])

    def test_java_class_resolves_sdk_class_inputs(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from hook_utils import java_class, jarray
from java import jclass
from java.lang import StringBuilder
from java.lang.reflect import Array, Modifier
class Parent:
    shared = 1
    def instance_method(self): pass
    @staticmethod
    def static_method(): pass
class Child(Parent): pass
class Plugin(BasePlugin):
    def on_plugin_load(self):
        string_builder = java_class("java.lang.StringBuilder")
        primitive = java_class("int")
        parent = java_class(Parent)
        child = java_class(Child)
        static_method = parent.getDeclaredMethod("static_method")
        instance_method = parent.getDeclaredMethod("instance_method")
        shared_field = parent.getDeclaredField("shared")
        inherited_method = child.getMethod("instance_method")
        inherited_field = child.getField("shared")
        declared_inherited_missing = False
        try:
            child.getDeclaredMethod("instance_method")
        except LookupError:
            declared_inherited_missing = True
        primitive_array = java_class("int[]")
        primitive_array_descriptor = java_class("[I")
        nested_array = java_class("int[][]")
        object_array = java_class("java.lang.String[]")
        reflected_array = Array.newInstance(int, 3)
        Array.set(reflected_array, 1, 42)
        invalid_primitive_store = False
        try:
            Array.set(reflected_array, 0, False)
        except TypeError:
            invalid_primitive_store = True
        reflected_matrix = Array.newInstance(int, 2, 2)
        Array.set(Array.get(reflected_matrix, 0), 1, 7)
        builder = StringBuilder()
        self.set_setting("class_lookup", [
            string_builder.getName(), string_builder.isInstance(builder),
            java_class(jclass("java.lang.StringBuilder")).getName(),
            java_class(builder.getClass()).getName(),
            primitive.getName(), primitive.isPrimitive(),
            parent.isAssignableFrom(child), child.getSuperclass().getName(),
            parent.getSimpleName(), parent.getPackageName(),
            Modifier.isPublic(static_method.getModifiers()),
            Modifier.isStatic(static_method.getModifiers()),
            Modifier.isStatic(instance_method.getModifiers()),
            Modifier.isStatic(shared_field.getModifiers()),
            inherited_method.getDeclaringClass() is Parent,
            inherited_field.getDeclaringClass() is Parent,
            declared_inherited_missing,
            primitive_array.getName(), primitive_array.isArray(),
            primitive_array.getComponentType().getName(),
            primitive_array.isInstance(jarray(primitive_array.getComponentType())([1, 2])),
            primitive_array_descriptor.getName(), nested_array.getName(),
            nested_array.getComponentType().getName(),
            object_array.getName(), object_array.getComponentType().getName(),
            java_class("android.missing.Type") is None,
            Array.getLength(reflected_array), Array.get(reflected_array, 1),
            Array.get(reflected_array, 0), Array.get(Array.get(reflected_matrix, 0), 1),
            invalid_primitive_store,
        ])
''')
        self.assertEqual(plugin.get_setting("class_lookup"), [
            "java.lang.StringBuilder", True,
            "java.lang.StringBuilder", "java.lang.StringBuilder", "int", True,
            True, "Xposed Test.Parent", "Parent", "Xposed Test",
            True, True, False, True, True, True, True,
            "[I", True, "int", True,
            "[I", "[[I", "[I",
            "[Ljava.lang.String;", "java.lang.String", True,
            3, 42, 0, 7, True])

    def test_java_sdk_dynamic_proxy_and_byte_array_imports(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from java import dynamic_proxy, jarray, jbyte
class Callback:
    def ready(self): raise NotImplementedError
class Plugin(BasePlugin):
    def on_plugin_load(self):
        Proxy = dynamic_proxy(Callback)
        class Listener(Proxy):
            def __init__(self): super().__init__(); self.called = False
            def ready(self): self.called = True
        listener = Listener()
        listener.ready()
        raw = jarray(jbyte)([0, 127, -128])
        invalid_byte = False
        try: jarray(jbyte)([128])
        except ValueError: invalid_byte = True
        defaults = jarray(jbyte)(3)
        self.set_setting("java_sdk_imports", [
            isinstance(listener, Callback), listener.called,
            list(raw), type(raw).__name__, invalid_byte, list(defaults),
        ])
''')
        self.assertEqual(plugin.get_setting("java_sdk_imports"), [
            True, True, [0, 127, -128], "_JavaArray", True, [0, 0, 0]])

    def test_chaquopy_dynamic_proxy_import_paths(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from java.chaquopy import dynamic_proxy
from java.chaquopy.dynamic_proxy import dynamic_proxy as module_dynamic_proxy
class Callback:
    def ready(self): raise NotImplementedError
class Plugin(BasePlugin):
    def on_plugin_load(self):
        Proxy = dynamic_proxy(Callback)
        ModuleProxy = module_dynamic_proxy(Callback)
        class Listener(Proxy):
            def ready(self): return "ready"
        class ModuleListener(ModuleProxy):
            def ready(self): return "module-ready"
        self.set_setting("chaquopy_proxy_imports", [
            Listener().ready(), ModuleListener().ready(),
        ])
''')
        self.assertEqual(plugin.get_setting("chaquopy_proxy_imports"), [
            "ready", "module-ready"])

    def test_telegram_messageobject_and_utilities_imports(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from org.telegram.messenger import MessageObject, R, Utilities
from java import dynamic_proxy
class Plugin(BasePlugin):
    def on_plugin_load(self):
        class Callback(dynamic_proxy(Utilities.Callback)):
            def run(self, value): return value + 1
        message = MessageObject({"id": 7, "text": "hello"})
        self.set_setting("telegram_model_imports", [
            isinstance(message, MessageObject), message.messageText,
            Callback().run(4), hasattr(R, "drawable"),
        ])
''')
        self.assertEqual(plugin.get_setting("telegram_model_imports"), [
            True, "hello", 5, False])

    def test_tgnet_base_types_and_request_delegate_imports(self):
        plugin = self._plugin('''
from base_plugin import BasePlugin
from java import dynamic_proxy
from org.telegram.tgnet import RequestDelegate, TLObject, TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self):
        class Delegate(dynamic_proxy(RequestDelegate)):
            def __init__(self): super().__init__(); self.called = False
            def run(self, response, error): self.called = response == "ok"
        delegate = Delegate()
        delegate.run("ok", None)
        request = TLRPC.TL_messages_getFullChat()
        self.set_setting("tl_base_types", [
            isinstance(request, TLObject), isinstance(delegate, RequestDelegate),
            delegate.called, request.getClass().getName(),
        ])
''')
        self.assertEqual(plugin.get_setting("tl_base_types"), [
            True, True, True, "android_telegram._GetFullChat"])


if __name__ == "__main__":
    unittest.main()
