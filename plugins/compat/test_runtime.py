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
        from android_telegram import _DesktopFile, _DesktopPluginsController
        from file_utils import get_plugins_dir
        controller = _DesktopPluginsController.getInstance()
        controller._registry = None
        controller.pluginsDir = _DesktopFile(get_plugins_dir())
        self.directory.cleanup()

    def test_desktop_message_exposes_tl_peer_objects(self):
        from org.telegram.tgnet import TLRPC
        from runtime import DesktopMessage

        message = DesktopMessage({
            "id": 12,
            "dialog_id": -123,
            "peer_id": -123,
            "peer_kind": "channel",
            "from_id": 456,
            "from_kind": "user",
            "fwd_from": {"from_id": 789, "from_kind": "user",
                "from_name": "Forwarded person", "channel_post": 11},
        })
        self.assertIsInstance(message.messageOwner.peer_id, TLRPC.TL_peerChannel)
        self.assertEqual(message.messageOwner.peer_id.channel_id, 123)
        self.assertIsInstance(message.messageOwner.from_id, TLRPC.TL_peerUser)
        self.assertEqual(message.messageOwner.from_id.user_id, 456)
        self.assertIsInstance(message.messageOwner.fwd_from.from_id,
            TLRPC.TL_peerUser)
        self.assertEqual(message.messageOwner.fwd_from.from_id.user_id, 789)
        self.assertEqual(message.messageOwner.fwd_from.from_name,
            "Forwarded person")
        self.assertIsNone(DesktopMessage({"id": 13}).messageOwner.fwd_from)

    def test_desktop_message_exposes_photo_document_and_reply_objects(self):
        from org.telegram.tgnet import TLRPC
        from runtime import DesktopMessage

        document = DesktopMessage({
            "id": 22,
            "media": {"kind": "document", "document": {
                "id": 789,
                "access_hash": "9876543210",
                "file_reference": "cmVm",
                "file_name": "clip.mp4",
                "mime_type": "video/mp4",
            }},
            "reply_to_msg_id": 21,
            "reply_message": {"id": 21, "text": "reply"},
        })
        self.assertIsInstance(document.messageOwner.media,
            TLRPC.TL_messageMediaDocument)
        self.assertEqual(document.messageOwner.media.document.id, 789)
        self.assertEqual(document.messageOwner.media.document.file_reference,
            b"ref")
        self.assertEqual(document.messageOwner.media.document.file_name,
            "clip.mp4")
        attributes = document.messageOwner.media.document.attributes
        self.assertEqual(attributes.size(), 1)
        self.assertIsInstance(attributes.get(0),
            TLRPC.TL_documentAttributeFilename)
        self.assertEqual(attributes.get(0).file_name, "clip.mp4")
        self.assertTrue(document.isDocument())
        self.assertTrue(document.isVideo())
        self.assertFalse(document.isVoice())
        self.assertFalse(document.isRoundVideo())
        self.assertFalse(document.isGif())
        self.assertFalse(document.isMusic())
        self.assertIsNotNone(document.messageOwner.reply_to)
        self.assertEqual(document.replyMessageObject.messageOwner.message,
            "reply")

        photo = DesktopMessage({
            "id": 23,
            "media": {"kind": "photo", "photo": {"id": 91}},
        })
        self.assertIsInstance(photo.messageOwner.media,
            TLRPC.TL_messageMediaPhoto)
        self.assertTrue(photo.isPhoto())

        text_only = DesktopMessage({
            "id": 25,
            "has_media": False,
            "media": {},
        })
        self.assertIsNone(text_only.messageOwner.media)
        self.assertTrue(text_only.isMediaEmpty())

    def test_desktop_message_entities_use_tl_objects_and_java_list_contract(self):
        from org.telegram.tgnet import TLRPC
        from android_telegram import _MessageEntity
        from runtime import DesktopMessage

        message = DesktopMessage({
            "id": 24,
            "text": "bold link",
            "entities": [
                {"type": "bold", "offset": 0, "length": 4},
                {"type": "text_link", "offset": 5, "length": 4,
                    "url": "https://example.com"},
            ],
        })
        self.assertEqual(message.messageOwner.entities.size(), 2)
        self.assertIsInstance(message.messageOwner.entities.get(0),
            _MessageEntity)
        self.assertEqual(message.messageOwner.entities.get(0).kind, "bold")
        self.assertEqual(message.messageOwner.entities.get(1).url,
            "https://example.com")
        clone = type(message.messageOwner.entities.get(1))()
        self.assertEqual(clone.kind, "text_link")
        clone.url = message.messageOwner.entities.get(1).url
        self.assertEqual(clone.url, "https://example.com")

    def test_messages_controller_returns_tlrpc_peer_entity_types(self):
        from org.telegram.tgnet import TLRPC
        from android_telegram import MessagesController

        self.runtime.set_selected_account(0)
        self.runtime.set_account_context(0, {
            "user": {"id": 9, "first_name": "Alice"},
            "chat": {"id": 77, "title": "Channel", "is_channel": True},
        })
        controller = MessagesController.getInstance(0)
        self.assertIsInstance(controller.getUser(9), TLRPC.TL_user)
        self.assertIsInstance(controller.getChat(77), TLRPC.TL_channel)

    def test_shared_config_proxy_save_preserves_existing_secret_privately(self):
        from android_telegram import SharedConfig
        from desktop_effects import collect_effects

        SharedConfig._loaded = False
        self.runtime.set_selected_account(0)
        self.runtime.set_account_context(0, {
            "proxy_list": [{"type": "mtproto", "host": "proxy.example",
                "port": 443}],
            "selected_proxy": {"type": "mtproto", "host": "proxy.example",
                "port": 443},
            "proxy_enabled": True,
        })
        proxy = SharedConfig.proxyList.get(0)
        self.assertEqual(proxy.address, "proxy.example")
        self.assertEqual(proxy.secret, "")
        self.assertEqual(proxy.proxy_type, "mtproto")
        with collect_effects() as effects:
            SharedConfig.saveProxyList()
        self.assertEqual(effects[0]["proxy_list"], [{
            "type": "mtproto", "host": "proxy.example", "port": 443,
            "user": "", "password": "",
        }])
        self.assertNotIn("enabled", effects[0])

    def test_shared_config_adds_mtproto_proxy_and_emits_secret_for_native_apply(self):
        from android_telegram import SharedConfig
        from desktop_effects import collect_effects

        SharedConfig._loaded = False
        self.runtime.set_selected_account(0)
        self.runtime.set_account_context(0, {"proxy_list": []})
        proxy = SharedConfig.ProxyInfo("proxy.example", 443, "", "", "secret")
        SharedConfig.addProxy(proxy)
        SharedConfig.currentProxy = proxy
        SharedConfig.proxyEnabled = True
        with collect_effects() as effects:
            SharedConfig.saveProxyList()
        self.assertEqual(effects[0]["selected"]["type"], "mtproto")
        self.assertEqual(effects[0]["selected"]["password"], "secret")
        self.assertEqual(effects[0]["proxy_list"][0]["password"], "secret")

    def test_connections_manager_emits_native_proxy_settings_effect(self):
        from android_telegram import ConnectionsManager
        from desktop_effects import collect_effects

        with collect_effects() as effects:
            ConnectionsManager.getInstance(0).setProxySettings(
                True, "proxy.example", 443, secret="secret")
        self.assertEqual(effects[0], {
            "type": "proxy_settings",
            "selected": {"type": "mtproto", "host": "proxy.example",
                "port": 443, "user": "", "password": "secret"},
            "enabled": True,
        })

    def test_raw_send_media_and_album_requests_are_serialized_for_desktop(self):
        from desktop_effects import collect_effects

        path = self.plugin("raw_media_send", '''
from base_plugin import BasePlugin
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self):
        media = TLRPC.TL_inputMediaPhoto()
        media.id = TLRPC.TL_inputPhoto()
        media.id.id, media.id.access_hash = 123, 456
        media.id.file_reference = b"ref"
        request = TLRPC.TL_messages_sendMedia()
        request.peer = TLRPC.TL_inputPeerChannel(77, 88)
        request.media, request.message, request.random_id = media, "caption", 9
        request.reply_to = TLRPC.TL_inputReplyToMessage()
        request.reply_to.reply_to_msg_id = 5
        request.reply_to.top_msg_id = 4
        markup = TLRPC.TL_replyInlineMarkup()
        row = TLRPC.TL_keyboardInlineButtonRow()
        button = TLRPC.TL_keyboardInlineButton()
        button.text = "Open"
        button.type = TLRPC.TL_inlineButtonTypeUrl("https://example.test")
        row.buttons.add(button)
        markup.rows.add(row)
        request.reply_markup = markup
        send_request(request, lambda response, error: None, account=3)

        document = TLRPC.TL_inputMediaDocument()
        document.id = TLRPC.TL_inputDocument()
        document.id.id, document.id.access_hash = 321, 654
        document.id.file_reference = b"doc"
        single = TLRPC.TL_inputSingleMedia()
        single.media, single.message, single.random_id = document, "album caption", 10
        album = TLRPC.TL_messages_sendMultiMedia()
        album.peer = TLRPC.TL_inputPeerChannel(77, 88)
        album.multi_media.add(single)
        send_request(album, lambda response, error: None, account=3)
''')
        self.runtime.set_selected_account(3)
        with collect_effects() as effects:
            self.runtime.load(path)
        self.assertEqual([effect["method"] for effect in effects], [
            "messages.sendMedia", "messages.sendMultiMedia"])
        self.assertEqual(effects[0]["params"]["peer"], {
            "kind": "channel", "id": 77, "access_hash": "88"})
        self.assertEqual(effects[0]["params"]["media"], {
            "kind": "photo", "id": 123, "access_hash": "456",
            "file_reference": "cmVm", "spoiler": False})
        self.assertEqual(effects[0]["params"]["reply_to"], {
            "message_id": 5, "top_id": 4})
        self.assertEqual(effects[0]["params"]["reply_markup"], {
            "kind": "inline", "rows": [[
                {"text": "Open", "kind": "url",
                    "url": "https://example.test"}]]})
        self.assertEqual(effects[1]["params"]["multi_media"][0]["media"], {
            "kind": "document", "id": 321, "access_hash": "654",
            "file_reference": "ZG9j", "spoiler": False})

    def plugin(self, name, body):
        path = self.root / (name + ".plugin")
        path.write_text(
            'from base_plugin import BasePlugin, HookResult, HookStrategy\n'
            f'__id__ = {name!r}\n__name__ = {name!r}\n' + body,
            encoding="utf-8",
        )
        return path

    def test_plugins_controller_exposes_exteragram_plugin_metadata_models(self):
        path = self.plugin("controller_model", '''
__author__ = "Plugin Author"
__description__ = "A plugin used to check the controller model"
__icon__ = "exteraPlugins/7"
__version__ = "2.3.1"
class ControllerModel(BasePlugin):
    pass
''')
        self.runtime.load(path)
        from com.exteragram.messenger.plugins import Plugin, PluginsController
        controller = PluginsController.getInstance()
        entries = controller.plugins.values().toArray()
        self.assertEqual(len(entries), 1)
        info = entries[0]
        self.assertIsInstance(info, Plugin)
        self.assertEqual(info.getId(), "controller_model")
        self.assertEqual(info.getName(), "controller_model")
        self.assertEqual(info.getDescription(),
            "A plugin used to check the controller model")
        self.assertEqual(info.getAuthor(), "Plugin Author")
        self.assertEqual(info.getVersion(), "2.3.1")
        self.assertEqual(info.getPack(), "exteraPlugins")
        self.assertEqual(info.getIndex(), 7)
        from android_telegram import DesktopFragment
        from com.exteragram.messenger.plugins.ui import PluginSettingsActivity
        from desktop_effects import collect_effects
        with collect_effects() as effects:
            self.assertTrue(DesktopFragment.getInstance(0).presentFragment(
                PluginSettingsActivity(info)))
        self.assertEqual(effects, [{"type": "open_plugin_settings",
            "plugin_id": "controller_model"}])
        self.runtime.unload("controller_model")
        self.assertEqual(controller.plugins.values().toArray(), [])

    def test_exteragram_python_engine_installs_and_updates_plugins(self):
        from registry import PluginRegistry
        from com.exteragram.messenger.plugins import PluginsController

        plugins_dir = self.root / "managed-plugins"
        registry = PluginRegistry(self.root / "registry.json")
        controller = PluginsController.getInstance()
        controller._registry = registry
        original = plugins_dir / "engine_update.plugin"
        plugins_dir.mkdir()
        original.write_text(
            '__id__ = "engine_update"\n__name__ = "Old name"\n'
            '__version__ = "1"\n'
            'from base_plugin import BasePlugin\n'
            'class EngineUpdate(BasePlugin):\n'
            '    def on_plugin_load(self): self.set_setting("loaded", "old")\n',
            encoding="utf-8")
        registry.register(original)
        registry.enable("engine_update", self.runtime)

        candidate = self.root / "engine-update.tmp"
        candidate.write_text(
            '__id__ = "engine_update"\n__name__ = "New name"\n'
            '__version__ = "2"\n'
            'from base_plugin import BasePlugin\n'
            'class EngineUpdate(BasePlugin):\n'
            '    def on_plugin_load(self): self.set_setting("loaded", "new")\n',
            encoding="utf-8")
        engine = controller.engines["python"]
        self.assertIsNotNone(engine)
        validation = engine.validatePluginFromFile(self.plugin(
            "engine_validation", "class EngineValidation(BasePlugin):\n    pass\n"))
        self.assertIsNone(validation.getError())
        self.assertEqual(validation.getPlugin().getId(), "engine_validation")

        class Callback:
            result = "not called"
            def run(self, value): self.result = value

        callback = Callback()
        engine.loadPluginFromFile(candidate, None, callback)
        self.assertIsNone(callback.result)
        self.assertEqual(registry.entries["engine_update"]["metadata"]["version"], "2")
        self.assertTrue(registry.entries["engine_update"]["enabled"])
        self.assertEqual(self.runtime._plugins["engine_update"][0].get_setting(
            "loaded"), "new")
        self.assertEqual(original.read_text(encoding="utf-8"), candidate.read_text(encoding="utf-8"))

    def test_exteragram_python_engine_rolls_back_failed_plugin_update(self):
        from registry import PluginRegistry
        from com.exteragram.messenger.plugins import PluginsController

        plugins_dir = self.root / "managed-plugins"
        plugins_dir.mkdir()
        registry = PluginRegistry(self.root / "registry.json")
        controller = PluginsController.getInstance()
        controller._registry = registry
        installed = plugins_dir / "engine_rollback.plugin"
        installed.write_text(
            '__id__ = "engine_rollback"\n__name__ = "Working version"\n'
            'from base_plugin import BasePlugin\n'
            'class EngineRollback(BasePlugin):\n'
            '    def on_plugin_load(self): self.set_setting("alive", True)\n',
            encoding="utf-8")
        registry.register(installed)
        registry.enable("engine_rollback", self.runtime)
        old_source = installed.read_bytes()
        old_sha = registry.entries["engine_rollback"]["sha256"]

        candidate = self.root / "broken-update.tmp"
        candidate.write_text(
            '__id__ = "engine_rollback"\n__name__ = "Broken version"\n'
            'from base_plugin import BasePlugin\n'
            'class EngineRollback(BasePlugin):\n'
            '    def on_plugin_load(self): raise RuntimeError("rejected")\n',
            encoding="utf-8")
        engine = controller.engines["python"]

        class Callback:
            result = None
            def run(self, value): self.result = value

        callback = Callback()
        error = engine.loadPluginFromFile(candidate, None, callback)
        self.assertIn("rejected", error)
        self.assertEqual(callback.result, error)
        self.assertEqual(installed.read_bytes(), old_source)
        self.assertEqual(registry.entries["engine_rollback"]["sha256"], old_sha)
        self.assertTrue(self.runtime.is_loaded("engine_rollback"))
        self.assertTrue(registry.entries["engine_rollback"]["enabled"])

    def test_exteragram_install_dialog_registers_plugin_after_confirmation(self):
        from registry import PluginRegistry
        from com.exteragram.messenger.plugins import PluginsController
        from runtime import _plugin_scope
        from ui.alert import BUTTON_POSITIVE, dispatch_action
        from desktop_effects import collect_effects

        registry = PluginRegistry(self.root / "registry.json")
        controller = PluginsController.getInstance()
        controller._registry = registry
        plugins_dir = self.root / "managed-plugins"
        plugins_dir.mkdir()
        from android_telegram import _DesktopFile
        controller.pluginsDir = _DesktopFile(str(plugins_dir))
        installer_path = self.plugin(
            "installer_host", "class InstallerHost(BasePlugin):\n    pass\n")
        self.runtime.load(installer_path)
        candidate = self.plugin(
            "install_candidate", "class InstallCandidate(BasePlugin):\n    pass\n")
        with _plugin_scope(self.runtime._plugins["installer_host"][0]):
            with collect_effects() as effects:
                controller.showInstallDialog(None, str(candidate), True)
        alert = next(effect for effect in effects
                     if effect["type"] == "alert_dialog")
        self.assertEqual(alert["message"], "install_candidate")
        with collect_effects() as install_effects:
            dispatch_action(alert["dialog_id"], BUTTON_POSITIVE)
        self.assertTrue(self.runtime.is_loaded("install_candidate"), install_effects)
        self.assertTrue(registry.entries["install_candidate"]["enabled"])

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

    def test_connections_manager_returns_account_server_time(self):
        from android_telegram import ConnectionsManager
        from unittest.mock import patch

        with patch("client_utils.monotonic", return_value=200), patch(
                "client_utils.wall_time", return_value=1_699_999_990):
            self.runtime.set_account_context(5, {"server_time": 1_700_000_000})
        with patch("android_telegram.time.monotonic", return_value=200):
            manager = ConnectionsManager.getInstance(5)
            self.assertEqual(manager.getCurrentTime(), 1_700_000_000)
            self.assertEqual(manager.getCurrentTimeMillis(), 1_700_000_000_000)
            self.assertEqual(manager.getTimeDifference(), 10)
        with patch("android_telegram.time.monotonic", return_value=205.9):
            self.assertEqual(manager.getCurrentTime(), 1_700_000_005)
            self.assertEqual(manager.getCurrentTimeMillis(), 1_700_000_005_900)

    def test_connections_manager_current_time_falls_back_without_context(self):
        from android_telegram import ConnectionsManager
        from unittest.mock import patch

        with patch("android_telegram.time.time", return_value=1_700_000_123.9):
            self.assertEqual(ConnectionsManager.getInstance(6).getCurrentTime(),
                1_700_000_123)

    def test_user_config_account_state_and_selected_account(self):
        from android_telegram import UserConfig

        self.runtime.set_account_context(0, {"self_user_id": 100})
        self.runtime.set_account_context(1, {"self_user_id": 200})
        self.runtime.set_account_context(2, {"self_user_id": 0})
        self.runtime.set_selected_account(1)

        self.assertEqual(UserConfig.selectedAccount, 1)
        self.assertEqual(UserConfig.getActivatedAccountsCount(), 2)
        self.assertTrue(UserConfig.getInstance(0).isClientActivated())
        self.assertTrue(UserConfig.getInstance(1).isClientActivated())
        self.assertFalse(UserConfig.getInstance(2).isClientActivated())

        self.runtime.set_account_context(0, {})
        self.assertEqual(UserConfig.getActivatedAccountsCount(), 1)

    def test_user_object_common_name_and_account_helpers(self):
        from types import SimpleNamespace
        from org.telegram.messenger import UserObject

        user = SimpleNamespace(id=42, first_name="Al", last_name="Example",
            username="alice", bot=True, self=False, contact=True)
        self.assertEqual(UserObject.getUserName(user), "Al Example")
        self.assertEqual(UserObject.getFirstName(user), "Al")
        self.assertEqual(UserObject.getFirstName(user, False), "Al Example")
        self.assertEqual(UserObject.getForcedFirstName(user), "Al")
        self.assertEqual(UserObject.getPublicUsername(user), "alice")
        self.assertTrue(UserObject.hasPublicUsername(user, "ALICE"))
        self.assertTrue(UserObject.isBot(user))
        self.assertTrue(UserObject.isContact(user))
        self.assertFalse(UserObject.isUserSelf(user))
        self.assertEqual(UserObject.getUserName(None), "Hidden Name")
        self.assertTrue(UserObject.isDeleted(SimpleNamespace(empty=True)))
        self.assertTrue(UserObject.isReplyUser(UserObject.REPLY_BOT))
        self.assertTrue(UserObject.isAnonymous(UserObject.ANONYMOUS))
        self.assertTrue(UserObject.isService(777000))

    def test_user_object_profile_color_and_emoji_helpers(self):
        from types import SimpleNamespace
        from org.telegram.messenger import UserObject

        user = SimpleNamespace(id=42, color_id=5,
            background_emoji_id="922337203685477580",
            profile_color_id=3, profile_background_emoji_id="111",
            emoji_status_document_id="222",
            emoji_status_pattern_document_id="333",
            emoji_status_collectible_id="444")
        self.assertEqual(UserObject.getColorId(user), 5)
        self.assertEqual(UserObject.getEmojiId(user), 922337203685477580)
        self.assertEqual(UserObject.getProfileColorId(user), 3)
        self.assertEqual(UserObject.getOnlyProfileEmojiId(user), 111)
        self.assertEqual(UserObject.getProfileEmojiId(user), 333)
        self.assertEqual(UserObject.getProfileCollectibleId(user), 444)
        self.assertEqual(UserObject.getEmojiStatusDocumentId(user), 222)
        self.assertEqual(UserObject.getColorId(SimpleNamespace(id=9)), 2)
        self.assertEqual(UserObject.getProfileEmojiId(SimpleNamespace(
            profile_background_emoji_id=7)), 7)

    def test_dialog_object_classifies_and_builds_telegram_dialog_ids(self):
        from types import SimpleNamespace
        from org.telegram.messenger import DialogObject

        encrypted = DialogObject.makeEncryptedDialogId(42)
        folder = DialogObject.makeFolderDialogId(3)
        self.assertTrue(DialogObject.isEncryptedDialog(encrypted))
        self.assertEqual(DialogObject.getEncryptedChatId(encrypted), 42)
        self.assertFalse(DialogObject.isEncryptedDialog(-encrypted))
        self.assertTrue(DialogObject.isFolderDialogId(folder))
        self.assertEqual(DialogObject.getFolderId(folder), 3)
        self.assertFalse(DialogObject.isUserDialog(folder))
        self.assertTrue(DialogObject.isUserDialog(42))
        self.assertTrue(DialogObject.isChatDialog(-42))
        self.assertFalse(DialogObject.isChatDialog(encrypted))
        self.assertEqual(DialogObject.getDialogId(SimpleNamespace(
            id=42, first_name="Alice")), 42)
        self.assertEqual(DialogObject.getDialogId(SimpleNamespace(
            id=42, title="Group")), -42)
        self.assertEqual(DialogObject.getPeerDialogId(SimpleNamespace(
            user_id=42, chat_id=0, channel_id=0)), 42)
        self.assertTrue(DialogObject.isChannel(SimpleNamespace(is_channel=True)))
        self.assertEqual(DialogObject.getLastMessageOrDraftDate(
            SimpleNamespace(last_message_date=10), SimpleNamespace(date=12)), 12)

    def test_chat_object_classifies_channel_types_and_membership(self):
        from types import SimpleNamespace
        from org.telegram.messenger import ChatObject

        broadcast = SimpleNamespace(is_channel=True)
        megagroup = SimpleNamespace(is_channel=True, megagroup=True)
        giga = SimpleNamespace(is_channel=True, megagroup=True, gigagroup=True)
        forum = SimpleNamespace(is_channel=True, megagroup=True, forum=True)
        self.assertTrue(ChatObject.isChannel(broadcast))
        self.assertTrue(ChatObject.isChannelAndNotMegaGroup(broadcast))
        self.assertTrue(ChatObject.isMegagroup(megagroup))
        self.assertFalse(ChatObject.isChannelOrGiga(megagroup))
        self.assertTrue(ChatObject.isChannelOrGiga(giga))
        self.assertTrue(ChatObject.isForum(forum))
        self.assertFalse(ChatObject.isMonoForum(forum))
        self.assertTrue(ChatObject.isInChat(megagroup))
        self.assertTrue(ChatObject.isNotInChat(SimpleNamespace(left=True)))
        self.assertTrue(ChatObject.isKickedFromChat(SimpleNamespace(kicked=True)))
        self.assertTrue(ChatObject.hasAdminRights(SimpleNamespace(
            admin_rights=SimpleNamespace(flags=1))))
        self.assertEqual(ChatObject.ACTION_MANAGE_WELCOME, 28)

        restrictions = SimpleNamespace(is_channel=True, megagroup=True,
            has_admin_rights=True, can_change_info=True,
            can_add_users=True, can_add_admins=False, can_block_users=True,
            can_delete_messages=True, can_post_messages=False,
            can_pin_messages=True, can_create_topics=False,
            can_manage_topics=True,
            can_manage_calls=True, can_manage_tags=False,
            can_manage_linked_chats=True, should_send_anonymously=False,
            can_add_bots=True, can_manage_my_tag=False,
            can_send_messages=True, can_send_photos=False,
            can_send_videos=True, can_send_round_video=False,
            can_send_voice=True, can_send_music=False,
            can_send_documents=True, can_send_stickers=False,
            can_send_gifs=False, can_send_polls=True,
            can_send_embed_links=True, can_send_media=True)
        self.assertTrue(ChatObject.canSendMessages(restrictions))
        self.assertTrue(ChatObject.canSendPlain(restrictions))
        self.assertFalse(ChatObject.canSendPhoto(restrictions))
        self.assertTrue(ChatObject.canSendVideo(restrictions))
        self.assertTrue(ChatObject.canSendVoice(restrictions))
        self.assertTrue(ChatObject.canSendDocument(restrictions))
        self.assertTrue(ChatObject.canSendPolls(restrictions))
        self.assertTrue(ChatObject.canSendEmbed(restrictions))
        self.assertTrue(ChatObject.canSendAnyMedia(restrictions))
        self.assertTrue(ChatObject.hasAdminRights(restrictions))
        self.assertTrue(ChatObject.canChangeChatInfo(restrictions))
        self.assertTrue(ChatObject.canAddUsers(restrictions))
        self.assertFalse(ChatObject.canAddAdmins(restrictions))
        self.assertTrue(ChatObject.canBlockUsers(restrictions))
        self.assertTrue(ChatObject.canDeleteMessages(restrictions))
        self.assertFalse(ChatObject.canPost(restrictions))
        self.assertTrue(ChatObject.canPinMessages(restrictions))
        self.assertFalse(ChatObject.canCreateTopic(restrictions))
        self.assertTrue(ChatObject.canManageTopics(restrictions))
        self.assertTrue(ChatObject.canManageCalls(restrictions))
        self.assertFalse(ChatObject.canManageTags(restrictions))
        self.assertTrue(ChatObject.canManageLinkedChats(restrictions))
        self.assertFalse(ChatObject.shouldSendAnonymously(restrictions))
        self.assertTrue(ChatObject.canAddBotsToChat(restrictions))
        self.assertFalse(ChatObject.canManageMyTag(restrictions))

    def test_messages_controller_exposes_only_loaded_full_peer_snapshots(self):
        from client_utils import peer_scope
        from android_telegram import MessagesController

        self.runtime.set_account_context(5, {"contact_users": [
            {"id": 88, "first_name": "Full", "about": "loaded bio",
                "full_loaded": True},
            {"id": 89, "first_name": "Basic", "about": "",
                "full_loaded": False},
        ]})
        controller = MessagesController.getInstance(5)
        with peer_scope({"chat": {"id": 77, "title": "Full group",
                "about": "group bio", "participants_count": 14,
                "full_loaded": True}}, 5):
            full_chat = controller.getChatFull(77)
            self.assertEqual((full_chat.id, full_chat.about,
                full_chat.participants_count), (77, "group bio", 14))
            self.assertIsNone(controller.getChatFull(78))
        full_user = controller.getUserFull(88)
        self.assertEqual((full_user.id, full_user.about), (88, "loaded bio"))
        self.assertIsNone(controller.getUserFull(89))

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

    def test_default_strategy_preserves_upstream_in_place_mutation(self):
        path = self.plugin("default_mutation", '''
class DefaultMutation(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        params.message = params.message.upper()
        return HookResult()
''')
        self.runtime.load(path)
        self.assertEqual(self.runtime.send_message(0, "hello")["message"], "HELLO")

    def test_modify_strategy_uses_mutated_params_when_result_params_is_omitted(self):
        path = self.plugin("modify_mutation", '''
class ModifyMutation(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        params.message += "!"
        return HookResult(strategy=HookStrategy.MODIFY)
''')
        self.runtime.load(path)
        self.assertEqual(self.runtime.send_message(0, "hello")["message"], "hello!")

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

    def test_upstream_dunder_metadata_and_edit_text(self):
        path = self.root / "sdk.plugin"
        path.write_text('''
from base_plugin import BasePlugin, HookResult
from plugin_settings import get_setting, set_setting
from ui.settings import EditText
__id__ = "sdk_plugin"
__name__ = "SDK Plugin"
__description__ = "Uses upstream exteraGram metadata"
__author__ = "Test"
__sdk_version__ = ">=1.4.6.5"
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()
        set_setting(self.id, "value", "ready")
    def create_settings(self):
        return [EditText(key="value", hint="Value", default="")]
    def on_send_message_hook(self, account, params):
        params.message += get_setting(self.id, "value", "")
        return HookResult(params=params)
''', encoding="utf-8")
        inspection = self.runtime.load(path)
        self.assertEqual(inspection.metadata["description"], "Uses upstream exteraGram metadata")
        self.assertEqual(inspection.metadata["sdk_version"], ">=1.4.6.5")
        self.assertEqual(self.runtime.settings("sdk_plugin")[0]["type"], "edit_text")
        self.assertEqual(self.runtime.send_message(0, "x")["message"], "xready")
        self.assertEqual(self.runtime._plugins["sdk_plugin"][0].get_setting("value"), "ready")

    def test_sdk_version_requirement_rejects_unsupported_host(self):
        path = self.plugin("newer_sdk", '''
__sdk_version__ = ">=1.4.7.0"
class Plugin(BasePlugin):
    pass
''')
        with self.assertRaisesRegex(ValueError, "supports SDK 1.4.6.5"):
            self.runtime.load(path)
        self.assertFalse(self.runtime.is_loaded("newer_sdk"))

    def test_plugin_local_import_and_cleanup(self):
        (self.root / "sibling.py").write_text("VALUE = 'loaded'\n", encoding="utf-8")
        path = self.plugin("with_sibling", '''
from base_plugin import BasePlugin
import sibling
class Plugin(BasePlugin):
    def on_plugin_load(self): self.set_setting("value", sibling.VALUE)
''')
        directory = str(self.root.resolve())
        self.assertNotIn(directory, __import__("sys").path)
        self.runtime.load(path)
        self.assertEqual(self.runtime._plugins["with_sibling"][0].get_setting("value"), "loaded")
        self.assertIn("sibling", __import__("sys").modules)
        self.runtime.unload("with_sibling")
        self.assertNotIn(directory, __import__("sys").path)
        self.assertNotIn("sibling", __import__("sys").modules)

    def test_application_lifecycle_events_and_late_enable(self):
        path = self.plugin("lifecycle", '''
from base_plugin import AppEvent, BasePlugin
class Plugin(BasePlugin):
    def on_app_event(self, event):
        current = self.get_setting("events", [])
        current.append(event.value)
        self.set_setting("events", current)
''')
        self.runtime.app_event("start")
        self.runtime.load(path)
        plugin = self.runtime._plugins["lifecycle"][0]
        self.assertEqual(plugin.get_setting("events"), ["start"])
        self.assertEqual(self.runtime.app_event("stop"), {})
        self.assertEqual(plugin.get_setting("events"), ["start", "stop"])

    def test_pause_resume_preserves_started_state_for_late_plugin_load(self):
        path = self.plugin("lifecycle_pause", '''
class Plugin(BasePlugin):
    def on_app_event(self, event):
        current = self.get_setting("events", [])
        current.append(event.value)
        self.set_setting("events", current)
''')
        self.runtime.app_event("start")
        self.runtime.app_event("pause")
        self.runtime.load(path)
        plugin = self.runtime._plugins["lifecycle_pause"][0]
        self.assertEqual(plugin.get_setting("events"), ["start"])
        self.runtime.app_event("resume")
        self.runtime.app_event("pause")
        self.assertEqual(plugin.get_setting("events"), [
            "start", "resume", "pause"])
        self.assertEqual(self.runtime.app_event("stop"), {})
        self.assertFalse(self.runtime._app_started)

    def test_selected_account_is_available_during_plugin_load(self):
        path = self.plugin("selected_account_load", '''
from base_plugin import BasePlugin
from client_utils import get_client, get_selected_account
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.set_setting("selected", get_selected_account())
        self.set_setting("client_account", get_client().account)
''')
        self.runtime.set_selected_account(6)
        self.runtime.load(path)
        plugin = self.runtime._plugins["selected_account_load"][0]
        self.assertEqual(plugin.get_setting("selected"), 6)
        self.assertEqual(plugin.get_setting("client_account"), 6)

    def test_global_notification_uses_plugin_scope_and_selected_account(self):
        path = self.plugin("active_account_notification", '''
from base_plugin import BasePlugin
from android_telegram import NotificationCenter, NotificationCenterDelegate
from client_utils import get_selected_account
class Delegate(NotificationCenterDelegate):
    def __init__(self, plugin): self.plugin = plugin
    def didReceivedNotification(self, notification_id, account, *args):
        self.plugin.set_setting("event", [notification_id, account, list(args),
            get_selected_account()])
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate(self)
        NotificationCenter.getGlobalInstance().addObserver(
            self.delegate, NotificationCenter.activeAccountChanged)
''')
        self.runtime.set_selected_account(2)
        self.runtime.load(path)
        delivered = self.runtime.dispatch_notification(
            "activeAccountChanged", account=2, global_center=True)
        self.assertEqual(delivered, 1)
        plugin = self.runtime._plugins["active_account_notification"][0]
        self.assertEqual(plugin.get_setting("event"), [
            253, -1, [], 2])

    def test_connection_state_notification_uses_sdk_query_and_empty_args(self):
        path = self.plugin("connection_state_notification", '''
from base_plugin import BasePlugin
from org.telegram.messenger import NotificationCenter, NotificationCenterDelegate
from org.telegram.tgnet import ConnectionsManager
class Delegate(NotificationCenterDelegate):
    def __init__(self, plugin): self.plugin = plugin
    def didReceivedNotification(self, notification_id, account, *args):
        state = ConnectionsManager.getInstance(account).getConnectionState()
        self.plugin.set_setting("event", [notification_id, account, list(args), state])
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.delegate = Delegate(self)
        NotificationCenter.getInstance(4).addObserver(
            self.delegate, NotificationCenter.didUpdateConnectionState)
''')
        self.runtime.set_selected_account(4)
        self.runtime.load(path)
        delivered = self.runtime.dispatch_connection_state(4, 3)
        self.assertEqual(delivered, 1)
        plugin = self.runtime._plugins["connection_state_notification"][0]
        self.assertEqual(plugin.get_setting("event"), [137, 4, [], 3])

    def test_connections_manager_direct_send_request_uses_desktop_bridge(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("connection_manager_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import get_account_instance, get_connections_manager
from org.telegram.tgnet import RequestDelegate, TLRPC
class Delegate(RequestDelegate):
    def __init__(self, plugin): self.plugin = plugin
    def run(self, response, error):
        self.plugin.set_setting("result", [
            getattr(getattr(response, "full_chat", None), "participants_count", None),
            getattr(error, "text", None)])
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        manager = get_connections_manager()
        request = TLRPC.TL_messages_getFullChat()
        request.chat_id = 77
        self.set_setting("account", manager.account)
        self.set_setting("same_manager", manager is
            get_account_instance().getConnectionsManager())
        self.set_setting("request_id", manager.sendRequest(request, Delegate(self)))
        return HookResult()
''')
        self.runtime.set_selected_account(1)
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(3, "trigger")
        self.assertEqual(len(effects), 1)
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 3,
            "method": "messages.getFullChat", "params": {"chat_id": 77}})
        plugin = self.runtime._plugins["connection_manager_request"][0]
        self.assertEqual(plugin.get_setting("account"), 3)
        self.assertTrue(plugin.get_setting("same_manager"))
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"full_chat": {"participants_count": 19}}})
        self.assertEqual(plugin.get_setting("result"), [19, None])

    def test_upstream_sdk_import_surface_and_account_queue(self):
        path = self.plugin("portable_sdk", '''
from base_plugin import (BasePlugin, HookResult, HookStrategy, MenuItemData,
    MenuItemType, AppEvent, MethodHook, HookFilter, hook_filters)
from client_utils import run_on_queue, get_selected_account
from ui.bulletin import BulletinHelper
from ui.alert import AlertDialogBuilder
from ui.settings import Header, Switch, Input, Divider
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        assert get_selected_account() == account
        return HookResult()
''')
        self.runtime.load(path)
        self.assertEqual(self.runtime.send_message(7, "test")["message"], "test")
        result = __import__("client_utils").run_on_queue(lambda: 42).result(timeout=2)
        self.assertEqual(result, 42)

    def test_bulletin_helper_emits_desktop_effects(self):
        from desktop_effects import collect_effects
        from ui.bulletin import BulletinHelper
        with collect_effects() as effects:
            self.assertTrue(BulletinHelper.show_info("Found 42 members"))
            self.assertTrue(BulletinHelper.showSuccess("Done", duration=1000))
            self.assertTrue(BulletinHelper.show_error("Failed", 3000))
            self.assertFalse(BulletinHelper.show_info(""))
        self.assertEqual(effects, [
            {"type": "bulletin", "text": "Found 42 members", "kind": "info", "duration": 2500},
            {"type": "bulletin", "text": "Done", "kind": "success", "duration": 1000},
            {"type": "bulletin", "text": "Failed", "kind": "error", "duration": 3500},
        ])

    def test_android_telegram_read_only_shims_for_member_count_plugin(self):
        path = self.plugin("telegram_shims", '''
from base_plugin import BasePlugin, HookResult
from client_utils import get_messages_controller
from org.telegram.messenger import ChatObject, DialogObject, UserConfig
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        controller = get_messages_controller()
        chat = controller.getChat(77)
        request = TLRPC.TL_channels_getFullChannel()
        request.channel = controller.getInputChannel(77)
        input_peer = controller.getInputPeer(-77)
        input_user = controller.getInputUser(88)
        self_input_user = controller.getInputUser(controller.getInputPeer(9))
        self.set_setting("observed", {
            "is_channel": ChatObject.isChannel(chat),
            "input_channel": request.channel.channel_id,
            "access_hash": request.channel.access_hash,
            "input_peer_kind": input_peer.kind,
            "input_peer_channel": input_peer.channel_id,
            "input_user_id": input_user.user_id,
            "self_input_user": self_input_user.kind,
            "dialog_id": params.peer,
            "self_user_id": UserConfig.getInstance(account).getClientUserId(),
            "current_user": UserConfig.getInstance(account).getCurrentUser().username,
            "is_secret": DialogObject.isEncryptedDialog(params.peer),
            "request_method": request.method,
        })
        return HookResult()
''')
        self.runtime.load(path)
        peer_context = {
            "dialog_id": -77,
            "self_user_id": 9.0,
            "self_user": {"id": 9, "username": "self_user"},
            "chat": {"id": 77, "title": "Example", "is_channel": True,
                "access_hash": 456, "participants_count": 12,
                "megagroup": True, "gigagroup": False},
            "user": {"id": 88, "username": "example_user",
                "access_hash": 789},
        }
        self.runtime.send_message(3, "hello", peer_context)
        self.assertEqual(self.runtime._plugins["telegram_shims"][0].get_setting("observed"), {
            "is_channel": True,
            "input_channel": 77,
            "access_hash": 456,
            "input_peer_kind": "channel",
            "input_peer_channel": 77,
            "input_user_id": 88,
            "self_input_user": "self",
            "dialog_id": -77,
            "self_user_id": 9,
            "current_user": "self_user",
            "is_secret": False,
            "request_method": "channels.getFullChannel",
        })

    def test_last_fragment_exposes_read_only_desktop_peer_context(self):
        path = self.plugin("last_fragment", '''
from base_plugin import BasePlugin, HookResult
from client_utils import get_last_fragment
from org.telegram.ui import LaunchActivity
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        fragment = get_last_fragment()
        chat = fragment.getCurrentChat()
        self.set_setting("observed", {
            "same_fragment": fragment is LaunchActivity.getSafeLastFragment(),
            "account": fragment.account,
            "dialog_id": fragment.getDialogId(),
            "topic_id": fragment.getTopicId(),
            "chat_title": getattr(chat, "title", None),
            "parent_activity": bool(fragment.getParentActivity()),
            "controller_account": fragment.getMessagesController().account,
            "connection_account": fragment.getConnectionsManager().account,
            "user_id": fragment.getUserConfig().getClientUserId(),
        })
        return HookResult()
''')
        self.runtime.set_selected_account(4)
        self.runtime.load(path)
        self.runtime.send_message(4, "trigger", {
            "dialog_id": -77, "topic_id": 9,
            "self_user_id": 501,
            "chat": {"id": 77, "title": "Example", "is_channel": True,
                "access_hash": 456, "megagroup": True},
        })
        self.assertEqual(self.runtime._plugins["last_fragment"][0]
            .get_setting("observed"), {
                "same_fragment": True, "account": 4, "dialog_id": -77,
                "topic_id": 9, "chat_title": "Example",
                "parent_activity": True, "controller_account": 4,
                "connection_account": 4, "user_id": 501,
            })

    def test_open_by_username_emits_native_navigation_effect(self):
        from desktop_effects import collect_effects
        path = self.plugin("open_username", '''
from base_plugin import BasePlugin, HookResult
from client_utils import get_last_fragment, get_messages_controller
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        controller = get_messages_controller()
        fragment = get_last_fragment()
        self.set_setting("opened", [
            controller.openByUserName("@ayugram", fragment, type=1),
            controller.openByUserName("support", fragment, type=0),
        ])
        return HookResult()
''')
        self.runtime.set_selected_account(5)
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual(self.runtime._plugins["open_username"][0]
            .get_setting("opened"), [True, True])
        self.assertEqual(effects, [
            {"type": "open_username", "account": 5,
                "username": "ayugram", "open_type": 1},
            {"type": "open_username", "account": 5,
                "username": "support", "open_type": 0},
        ])

    def test_chat_member_count_plugin_request_callback_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("chat_member_count_bridge", '''
from base_plugin import BasePlugin, HookResult, HookStrategy
from client_utils import RequestCallback, get_client, get_messages_controller, send_request
from org.telegram.messenger import ChatObject
from org.telegram.tgnet import TLRPC
from ui.bulletin import BulletinHelper
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        if params.message != ".members": return HookResult()
        chat = get_messages_controller().getChat(77)
        if ChatObject.isChannel(chat):
            request = TLRPC.TL_channels_getFullChannel()
            request.channel = get_messages_controller().getInputChannel(77)
            get_client(account).send_request(request, RequestCallback(self.on_result))
        else:
            request = TLRPC.TL_messages_getFullChat()
            request.chat_id = 77
            send_request(request, self.on_result)
        return HookResult(strategy=HookStrategy.CANCEL)
    def on_result(self, response, error):
        if error is not None: BulletinHelper.show_error(error.text)
        else: BulletinHelper.show_info(str(response.full_chat.participants_count))
''')
        self.runtime.load(path)
        peer_context = {"dialog_id": -77, "chat": {"id": 77,
            "is_channel": True, "access_hash": "456", "participants_count": 12,
            "megagroup": True, "gigagroup": False}}
        with collect_effects() as effects:
            result = self.runtime.send_message(3, ".members", peer_context)
        self.assertTrue(result["cancelled"])
        self.assertEqual(len(effects), 1)
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request",
            "account": 3, "method": "channels.getFullChannel",
            "params": {"channel_id": 77, "access_hash": "456"}})
        request_id = effects[0]["request_id"]
        with collect_effects() as callback_effects:
            delivered = dispatch(self.runtime, {"op": "request_result",
                "request_id": request_id, "response": {"full_chat": {
                    "participants_count": 1234}}})
        self.assertEqual(delivered, {"delivered": True})
        self.assertEqual(callback_effects, [{"type": "bulletin",
            "text": "1234", "kind": "info", "duration": 2500}])
        basic_context = {"dialog_id": -88, "chat": {"id": 88,
            "title": "Test group", "is_channel": False,
            "participants_count": 8}}
        with collect_effects() as basic_effects:
            basic_hook = self.runtime.send_message(3, ".members", basic_context)
        self.assertTrue(basic_hook["cancelled"])
        self.assertEqual(basic_effects[0]["method"], "messages.getFullChat")
        with collect_effects() as basic_callback_effects:
            dispatch(self.runtime, {"op": "request_result",
                "request_id": basic_effects[0]["request_id"],
                "response": {"full_chat": {"participants_count": 8,
                    "participants_available": True}}})
        self.assertEqual(basic_callback_effects, [{"type": "bulletin",
            "text": "8", "kind": "info", "duration": 2500}])

    def test_chat_member_count_plugin_reads_java_style_participant_vector(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("chat_member_count_participants", '''
from base_plugin import BasePlugin, HookResult, HookStrategy
from client_utils import send_request
from org.telegram.tgnet import TLRPC
from ui.bulletin import BulletinHelper
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        if params.message != ".members": return HookResult()
        request = TLRPC.TL_messages_getFullChat()
        request.chat_id = 77
        send_request(request, self.on_result)
        return HookResult(strategy=HookStrategy.CANCEL)
    def on_result(self, response, error):
        members = response.full_chat.participants.participants
        BulletinHelper.show_info(str(members.size()))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            result = self.runtime.send_message(3, ".members", {
                "dialog_id": -77, "chat": {"id": 77, "is_channel": False}})
        self.assertTrue(result["cancelled"])
        request_id = effects[0]["request_id"]
        with collect_effects() as callback_effects:
            dispatch(self.runtime, {"op": "request_result",
                "request_id": request_id, "response": {"full_chat": {
                    "participants": {"participants": [
                        {"user_id": 1}, {"user_id": 2}, {"user_id": 3}]}}}})
        self.assertEqual(callback_effects, [{"type": "bulletin",
            "text": "3", "kind": "info", "duration": 2500}])

    def test_contacts_controller_reads_account_scoped_desktop_snapshot(self):
        path = self.plugin("contacts_controller_snapshot", '''
from base_plugin import BasePlugin, HookResult
from client_utils import get_account_instance, get_contacts_controller, get_messages_controller
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        controller = get_contacts_controller()
        contact = controller.contacts.get(0)
        user = get_messages_controller().getUser(contact.user_id)
        self.set_setting("result", (
            controller.account,
            controller.contactsLoaded,
            controller.isLoadingContacts(),
            controller.contactsDict.get(contact.user_id).user_id,
            user.first_name,
            get_account_instance().getContactsController() is controller,
        ))
        return HookResult()
''')
        self.runtime.load(path)
        self.runtime.send_message(5, "check", {
            "contacts_loaded": True,
            "contacts": [{"user_id": 94, "mutual": True}],
            "contact_users": [{"id": 94, "first_name": "Contact",
                "last_name": "User", "username": "contact", "bot": False,
                "access_hash": "123"}],
        })
        self.assertEqual(self.runtime._plugins["contacts_controller_snapshot"][0]
            .get_setting("result"), (5, True, False, 94, "Contact", True))

    def test_contacts_controller_uses_cached_account_snapshot_during_load(self):
        self.runtime.set_selected_account(5)
        self.runtime.set_account_context(5, {
            "self_user_id": 500.0,
            "self_user": {"id": 500, "username": "my_account"},
            "contacts_loaded": True,
            "contacts": [{"user_id": 94, "mutual": True}],
            "contact_users": [{"id": 94, "first_name": "Contact",
                "last_name": "User", "username": "contact", "bot": False,
                "access_hash": "123"}],
        })
        path = self.plugin("contacts_controller_on_load", '''
from base_plugin import BasePlugin
from client_utils import get_contacts_controller, get_messages_controller, get_user_config
class Plugin(BasePlugin):
    def on_plugin_load(self):
        controller = get_contacts_controller()
        contact = controller.contacts.get(0)
        self.set_setting("snapshot", (
            controller.contactsLoaded,
            controller.contactsDict.get(contact.user_id).user_id,
            get_messages_controller().getUser(contact.user_id).first_name,
            get_user_config().getClientUserId(),
            get_user_config().getCurrentUser().username,
            get_contacts_controller(6).contacts.size(),
        ))
''')
        self.runtime.load(path)
        self.assertEqual(self.runtime._plugins["contacts_controller_on_load"][0]
            .get_setting("snapshot"), (True, 94, "Contact", 500,
                "my_account", 0))

    def test_send_request_can_target_explicit_account_and_scopes_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch

        path = self.plugin("explicit_request_account", '''
from base_plugin import BasePlugin, HookResult
from client_utils import get_hook_account, send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getFullChat()
        request.chat_id = 77
        send_request(request, self.on_result, account=8)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("callback_account", get_hook_account())
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(3, "trigger")
        self.assertEqual(effects[0]["account"], 8)
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"full_chat": {"participants_count": 4}}})
        plugin = self.runtime._plugins["explicit_request_account"][0]
        self.assertEqual(plugin.get_setting("callback_account"), 8)

    def test_channel_participant_plugin_request_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("channel_participant", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_channels_getParticipant()
        request.channel = TLRPC.TL_inputChannel(77, 456)
        request.participant = TLRPC.TL_inputPeerSelf()
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(response.participant, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "channels.getParticipant", "params": {
                "channel_id": 77, "access_hash": "456",
                "participant": {"kind": "self", "id": 0,
                    "access_hash": "0"}}})
        dump = '''{ channelParticipant
  participant: { channelParticipantAdmin
    user_id: 9 [LONG],
  }
}'''
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["channel_participant"][0]
            .get_setting("result"), ["channelParticipant", "channelParticipantAdmin", None])

    def test_channel_participants_request_filters_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("channel_participants", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        filters = [
            TLRPC.TL_channelParticipantsRecent(),
            TLRPC.TL_channelParticipantsAdmins(),
            TLRPC.TL_channelParticipantsBots(),
            TLRPC.TL_channelParticipantsSearch("alice"),
            TLRPC.TL_channelParticipantsBanned("spam"),
            TLRPC.TL_channelParticipantsKicked("troll"),
            TLRPC.TL_channelParticipantsContacts("bob"),
            TLRPC.TL_channelParticipantsMentions("reply", 42),
            TLRPC.TL_channelParticipantsMentions(None, 77),
        ]
        for participant_filter in filters:
            request = TLRPC.TL_channels_getParticipants()
            request.channel = TLRPC.TL_inputChannel(77, 456)
            request.filter = participant_filter
            request.offset = 3
            request.limit = 17
            request.hash = -9
            send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(response, "count", None), getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        expected_filters = [
            {"kind": "recent"}, {"kind": "admins"}, {"kind": "bots"},
            {"kind": "search", "q": "alice"},
            {"kind": "banned", "q": "spam"},
            {"kind": "kicked", "q": "troll"},
            {"kind": "contacts", "q": "bob"},
            {"kind": "mentions", "q": "reply", "top_msg_id": 42},
            {"kind": "mentions", "top_msg_id": 77},
        ]
        self.assertEqual(len(effects), 9)
        for effect, expected_filter in zip(effects, expected_filters):
            self.assertEqual({key: value for key, value in effect.items()
                if key != "request_id"}, {"type": "rpc_request", "account": 5,
                "method": "channels.getParticipants", "params": {
                    "channel_id": 77, "access_hash": "456",
                    "filter": expected_filter, "offset": 3, "limit": 17,
                    "hash": "-9"}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ channels_channelParticipants count: 2 [INT] }"}})
        self.assertEqual(self.runtime._plugins["channel_participants"][0]
            .get_setting("result"), ["channels_channelParticipants", 2, None])

    def test_contacts_get_contacts_request_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("contacts_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_contacts_getContacts()
        request.hash = 123456789
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "contacts.getContacts", "params": {"hash": "123456789"}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ contacts.contactsNotModified }"}})
        self.assertEqual(self.runtime._plugins["contacts_request"][0]
            .get_setting("result"), ["contacts.contactsNotModified", None])

    def test_contacts_search_request_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("contacts_search_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_contacts_search()
        request.q = "alice"
        request.limit = 25
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "contacts.search", "params": {"q": "alice", "limit": 25}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ contacts_found }"}})
        self.assertEqual(self.runtime._plugins["contacts_search_request"][0]
            .get_setting("result"), ["contacts_found", None])

    def test_contacts_resolve_username_request_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("resolve_username_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_contacts_resolveUsername()
        request.username = "@alice"
        request.referer = "plugin"
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "contacts.resolveUsername", "params": {
                "username": "alice", "referer": "plugin"}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ contacts_resolvedPeer }"}})
        self.assertEqual(self.runtime._plugins["resolve_username_request"][0]
            .get_setting("result"), ["contacts_resolvedPeer", None])

    def test_contacts_resolve_username_rejects_bad_arguments(self):
        path = self.plugin("resolve_username_invalid", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_contacts_resolveUsername()
        request.username = "  @  "
        try:
            send_request(request, lambda response, error: None)
        except ValueError as error:
            self.set_setting("error", str(error))
        return HookResult()
''')
        self.runtime.load(path)
        self.runtime.send_message(5, "trigger")
        self.assertEqual(self.runtime._plugins["resolve_username_invalid"][0]
            .get_setting("error"),
            "contacts.resolveUsername username must not be empty")

    def test_contacts_resolve_phone_request_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("resolve_phone_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_contacts_resolvePhone()
        request.phone = " +15551234567 "
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "contacts.resolvePhone",
            "params": {"phone": "+15551234567"}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ contacts_resolvedPeer }"}})
        self.assertEqual(self.runtime._plugins["resolve_phone_request"][0]
            .get_setting("result"), ["contacts_resolvedPeer", None])

    def test_contacts_resolve_phone_rejects_empty_number(self):
        path = self.plugin("resolve_phone_invalid", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_contacts_resolvePhone()
        request.phone = "  "
        try:
            send_request(request, lambda response, error: None)
        except ValueError as error:
            self.set_setting("error", str(error))
        return HookResult()
''')
        self.runtime.load(path)
        self.runtime.send_message(5, "trigger")
        self.assertEqual(self.runtime._plugins["resolve_phone_invalid"][0]
            .get_setting("error"),
            "contacts.resolvePhone phone must not be empty")

    def test_contacts_get_blocked_request_round_trip_and_story_flag(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_blocked_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()
        self.results = []
    def on_send_message_hook(self, account, params):
        regular = TLRPC.TL_contacts_getBlocked()
        regular.offset = 0
        regular.limit = 25
        send_request(regular, self.on_result)
        stories = TLRPC.TL_contacts_getBlocked()
        stories.offset = 25
        stories.limit = 25
        stories.my_stories_from = True
        send_request(stories, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.results.append([getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual([{key: value for key, value in effect.items()
            if key != "request_id"} for effect in effects], [
                {"type": "rpc_request", "account": 5,
                    "method": "contacts.getBlocked", "params": {
                        "offset": 0, "limit": 25, "my_stories_from": False}},
                {"type": "rpc_request", "account": 5,
                    "method": "contacts.getBlocked", "params": {
                        "offset": 25, "limit": 25, "my_stories_from": True}},
            ])
        for effect in effects:
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effect["request_id"],
                "response": {"__tl_dump__": "{ contacts_blockedSlice count: 25 }"}})
        self.assertEqual(self.runtime._plugins["get_blocked_request"][0].results,
            [["contacts_blockedSlice", None], ["contacts_blockedSlice", None]])

    def test_contacts_get_blocked_rejects_invalid_pagination(self):
        path = self.plugin("get_blocked_invalid", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_contacts_getBlocked()
        request.limit = 101
        try:
            send_request(request, lambda response, error: None)
        except ValueError as error:
            self.set_setting("error", str(error))
        return HookResult()
''')
        self.runtime.load(path)
        self.runtime.send_message(5, "trigger")
        self.assertEqual(self.runtime._plugins["get_blocked_invalid"][0]
            .get_setting("error"),
            "contacts.getBlocked limit must be between 1 and 100")

    def test_messages_get_dialog_filters_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("dialog_filters_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        send_request(TLRPC.TL_messages_getDialogFilters(), self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "messages.getDialogFilters", "params": {}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ messages_dialogFilters }"}})
        self.assertEqual(self.runtime._plugins["dialog_filters_request"][0]
            .get_setting("result"), ["messages_dialogFilters", None])

    def test_contacts_get_contact_ids_returns_integer_vector(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("contact_ids_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_contacts_getContactIDs()
        request.hash = -1234567890123
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.size(), response[0],
            response[1], response[2], getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "contacts.getContactIDs", "params": {
                "hash": "-1234567890123"}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "[ vector<0x00000000> (3)\n"
                "  11 [INT],\n  42 [INT],\n  73 [INT]\n]"}})
        self.assertEqual(self.runtime._plugins["contact_ids_request"][0]
            .get_setting("result"), (3, 11, 42, 73, None))

    def test_contacts_get_statuses_round_trip_preserves_user_statuses(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("contact_statuses_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        send_request(TLRPC.TL_contacts_getStatuses(), self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.size(),
            response[0].user_id, response[0].status.__tl_type__,
            response[0].status.expires, response[1].user_id,
            response[1].status.__tl_type__, response[1].status.was_online,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "contacts.getStatuses", "params": {}})
        dump = '''[ vector<0x00000000> (2)
  { contactStatus user_id: 7 [LONG],
    status: { userStatusOnline expires: 123 [INT] }
  },
  { contactStatus user_id: 9 [LONG],
    status: { userStatusOffline was_online: 50 [INT] }
  }
]'''
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["contact_statuses_request"][0]
            .get_setting("result"), (2, 7, "userStatusOnline", 123,
                9, "userStatusOffline", 50, None))

    def test_messages_get_peer_dialogs_round_trip_for_all_input_dialog_peers(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("peer_dialogs_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getPeerDialogs()
        request.peers.add(TLRPC.TL_inputDialogPeer(
            TLRPC.TL_inputPeerUser(42, 123)))
        request.peers.add(TLRPC.TL_inputDialogPeer(TLRPC.TL_inputPeerSelf()))
        request.peers.add(TLRPC.TL_inputDialogPeer(
            TLRPC.TL_inputPeerChat(55)))
        request.peers.add(TLRPC.TL_inputDialogPeer(
            TLRPC.TL_inputPeerChannel(77, 456)))
        request.peers.add(TLRPC.TL_inputDialogPeerFolder(1))
        request.peers.add(TLRPC.TL_inputDialogPeerCommunity(
            TLRPC.TL_inputChannel(88, 789)))
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "messages.getPeerDialogs", "params": {"peers": [
                {"kind": "peer", "peer": {"kind": "user", "id": 42,
                    "access_hash": "123"}},
                {"kind": "peer", "peer": {"kind": "self"}},
                {"kind": "peer", "peer": {"kind": "chat", "id": 55,
                    "access_hash": "0"}},
                {"kind": "peer", "peer": {"kind": "channel", "id": 77,
                    "access_hash": "456"}},
                {"kind": "folder", "folder_id": 1},
                {"kind": "community", "channel_id": 88,
                    "access_hash": "789"},
            ]}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ messages_peerDialogs }"}})
        self.assertEqual(self.runtime._plugins["peer_dialogs_request"][0]
            .get_setting("result"), ["messages_peerDialogs", None])

    def test_messages_get_peer_dialogs_rejects_empty_peer_list(self):
        path = self.plugin("peer_dialogs_invalid", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        try:
            send_request(TLRPC.TL_messages_getPeerDialogs(),
                lambda response, error: None)
        except ValueError as error:
            self.set_setting("error", str(error))
        return HookResult()
''')
        self.runtime.load(path)
        self.runtime.send_message(5, "trigger")
        self.assertEqual(self.runtime._plugins["peer_dialogs_invalid"][0]
            .get_setting("error"),
            "messages.getPeerDialogs requires 1 to 100 input dialog peers")

    def test_messages_get_pinned_dialogs_request(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("pinned_dialogs_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getPinnedDialogs()
        request.folder_id = 1
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "messages.getPinnedDialogs", "params": {"folder_id": 1}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ messages_peerDialogs }"}})
        self.assertEqual(self.runtime._plugins["pinned_dialogs_request"][0]
            .get_setting("result"), ["messages_peerDialogs", None])

    def test_android_ui_thread_callback_runs_through_worker_dispatch(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("ui_thread_callback", '''
from android_utils import run_on_ui_thread
from base_plugin import BasePlugin, HookResult
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        run_on_ui_thread(lambda: self.set_setting("callback_ran", True))
        return HookResult()
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual(effects[0]["type"], "schedule_ui_callback")
        plugin = self.runtime._plugins["ui_thread_callback"][0]
        self.assertIsNone(plugin.get_setting("callback_ran"))
        dispatch(self.runtime, {"op": "ui_callback",
            "callback_id": effects[0]["callback_id"]})
        self.assertTrue(plugin.get_setting("callback_ran"))

    def test_android_ui_thread_callback_is_inert_after_plugin_unload(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("ui_thread_callback_unload", '''
from android_utils import run_on_ui_thread
from base_plugin import BasePlugin, HookResult
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        run_on_ui_thread(lambda: self.set_setting("callback_ran", True))
        return HookResult()
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.runtime.unload("ui_thread_callback_unload")
        self.assertIsNone(dispatch(self.runtime, {"op": "ui_callback",
            "callback_id": effects[0]["callback_id"]}))

    def test_users_get_full_user_self_request_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("full_user_request", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_users_getFullUser()
        request.id = TLRPC.TL_inputUserSelf()
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [getattr(response, "__tl_type__", None),
            getattr(error, "text", None)])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "trigger")
        self.assertEqual({key: value for key, value in effects[0].items()
            if key != "request_id"}, {"type": "rpc_request", "account": 5,
            "method": "users.getFullUser", "params": {
                "id": {"kind": "self", "id": 0, "access_hash": "0"}}})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"__tl_dump__": "{ users.userFull }"}})
        self.assertEqual(self.runtime._plugins["full_user_request"][0]
            .get_setting("result"), ["users.userFull", None])

    def test_read_message_contents_request_and_response_round_trip(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("read_message_contents", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from java.lang import Integer
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_readMessageContents()
        request.id.add(Integer(42))
        request.id.add(Integer(43))
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.pts, response.pts_count,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0]["method"], "messages.readMessageContents")
        self.assertEqual(effects[0]["params"], {"id": [42, 43]})
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"pts": 120, "pts_count": 2}})
        self.assertEqual(self.runtime._plugins["read_message_contents"][0]
            .get_setting("result"), (120, 2, None))

    def test_get_messages_decodes_tl_response_for_request_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_messages", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from java.lang import Integer
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getMessages()
        request.id.add(Integer(42))
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.messages[0].id, response.messages[0].message,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getMessages")
        self.assertEqual(effects[0]["params"], {"id": [42]})
        dump = '''{ messages
  messages: [ vector<0x00000000> (1)
    { message
      id: 42 [INT],
      message: "hello" [STRING]
    },
  ]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["get_messages"][0]
            .get_setting("result"), ("messages", 42, "hello", None))

    def test_get_channel_messages_decodes_tl_response_for_request_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_channel_messages", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from java.lang import Integer
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_channels_getMessages()
        request.channel = TLRPC.TL_inputChannel(123, 456789)
        request.id.add(Integer(42))
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.messages[0].id, response.messages[0].message,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "channels.getMessages")
        self.assertEqual(effects[0]["params"], {
            "channel_id": 123, "access_hash": "456789", "id": [42]})
        dump = '''{ channelMessages
  messages: [ vector<0x00000000> (1)
    { message
      id: 42 [INT],
      message: "hello from channel" [STRING]
    },
  ]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["get_channel_messages"][0]
            .get_setting("result"), ("channelMessages", 42,
                "hello from channel", None))

    def test_get_poll_results_request_uses_peer_and_poll_hash(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_poll_results", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from java.lang import Integer
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getPollResults()
        request.peer = TLRPC.TL_inputPeerChannel(321, 987654)
        request.msg_id = 72
        request.poll_hash = 1234567890123
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (len(response.updates),
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getPollResults")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 321,
                "access_hash": "987654"},
            "msg_id": 72, "poll_hash": "1234567890123"})
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"updates": []}})
        self.assertEqual(self.runtime._plugins["get_poll_results"][0]
            .get_setting("result"), (0, None))

    def test_get_message_edit_data_uses_peer_and_message_id(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_message_edit_data", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getMessageEditData()
        request.peer = TLRPC.TL_inputPeerUser(123, 456789)
        request.id = 72
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.type, getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getMessageEditData")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "user", "id": 123,
                "access_hash": "456789"}, "id": 72})
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"type": "messageEditData"}})
        self.assertEqual(self.runtime._plugins["get_message_edit_data"][0]
            .get_setting("result"), ("messageEditData", None))

    def test_get_message_reactions_list_uses_filters_and_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_message_reactions_list", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getMessageReactionsList()
        request.peer = TLRPC.TL_inputPeerChannel(321, 987654)
        request.id = 72
        request.reaction = TLRPC.TL_reactionEmoji("🔥")
        request.offset = "next-page"
        request.limit = 25
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (getattr(response, "__tl_type__", None),
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"],
            "messages.getMessageReactionsList")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 321,
                "access_hash": "987654"}, "id": 72,
            "reaction": {"kind": "emoji", "emoticon": "🔥"},
            "offset": "next-page", "limit": 25})
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__":
                    "{ messages_messageReactionsList count:3 }"}})
        self.assertEqual(self.runtime._plugins["get_message_reactions_list"][0]
            .get_setting("result"), ("messages_messageReactionsList", None))

    def test_get_message_read_participants_uses_peer_and_message_id(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_message_read_participants", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getMessageReadParticipants()
        request.peer = TLRPC.TL_inputPeerChannel(321, 987654)
        request.msg_id = 72
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [(item.user_id, item.date)
            for item in response])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"],
            "messages.getMessageReadParticipants")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 321,
                "access_hash": "987654"}, "msg_id": 72})
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__":
                    "[ vector<0x00000000> (1)\n"
                    "  { readParticipantDate user_id:123 [LONG],\n"
                    "    date:456 [INT] } ]"}})
        self.assertEqual(self.runtime._plugins[
            "get_message_read_participants"][0].get_setting("result"),
            [(123, 456)])

    def test_get_messages_views_sends_peer_ids_and_increment(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_messages_views", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getMessagesViews()
        request.peer = TLRPC.TL_inputPeerChannel(321, 987654)
        request.id.add(72)
        request.id.add(73)
        request.increment = False
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", [item.views for item in response.views])
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getMessagesViews")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 321,
                "access_hash": "987654"}, "id": [72, 73],
            "increment": False})
        dump = '''{ messages_messageViews
  views: [ vector<0x00000000> (2)
    { messageViews views: 100 [INT] }
    { messageViews views: 200 [INT] }
  ]
  chats: [ vector<0x00000000> (0)
  ]
  users: [ vector<0x00000000> (0)
  ]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["get_messages_views"][0]
            .get_setting("result"), [100, 200])

    def test_get_available_reactions_sends_hash_and_decodes_response(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_available_reactions", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getAvailableReactions()
        request.hash = 0
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", getattr(response, "__tl_type__", None))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getAvailableReactions")
        self.assertEqual(effects[0]["params"], {"hash": 0})
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__":
                    "{ messages_availableReactions hash:1 }"}})
        self.assertEqual(self.runtime._plugins["get_available_reactions"][0]
            .get_setting("result"), "messages_availableReactions")

    def test_send_reaction_sends_reaction_vector_and_flags(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("send_reaction", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_sendReaction()
        request.peer = TLRPC.TL_inputPeerChannel(321, 987654)
        request.msg_id = 72
        request.reaction.add(TLRPC.TL_reactionEmoji("🔥"))
        request.reaction.add(TLRPC.TL_reactionCustomEmoji(87654321))
        request.big = True
        request.add_to_recent = True
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", getattr(response, "__tl_type__", None))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.sendReaction")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 321,
                "access_hash": "987654"}, "msg_id": 72,
            "reaction": [
                {"kind": "emoji", "emoticon": "🔥"},
                {"kind": "custom_emoji", "document_id": "87654321"}],
            "big": True, "add_to_recent": True})
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": "{ updates }"}})
        self.assertEqual(self.runtime._plugins["send_reaction"][0]
            .get_setting("result"), "updates")

    def test_get_chats_decodes_tl_response_for_request_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_chats", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from java.lang import Long
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getChats()
        request.id.add(Long(1234567890123))
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.chats[0].id, response.chats[0].title,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getChats")
        self.assertEqual(effects[0]["params"], {"id": [1234567890123]})
        dump = '''{ chats
  chats: [ vector<0x00000000> (1)
    { chat
      id: 1234567890123 [LONG],
      title: "Test group" [STRING]
    },
  ]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["get_chats"][0]
            .get_setting("result"), ("chats", 1234567890123, "Test group", None))

    def test_get_users_accepts_self_and_decodes_tl_response(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_users", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_users_getUsers()
        request.id.add(TLRPC.TL_inputUser(42, 123456))
        request.id.add(TLRPC.TL_inputUserSelf())
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (len(response), response[0].id,
            response[0].first_name, getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "users.getUsers")
        self.assertEqual(effects[0]["params"], {"id": [
            {"kind": "user", "id": 42, "access_hash": "123456"},
            {"kind": "self"}]})
        dump = '''[ vector<0x00000000> (1)
  { user
    id: 42 [LONG],
    first_name: "Alice" [STRING]
  },
]'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["get_users"][0]
            .get_setting("result"), (1, 42, "Alice", None))

    def test_get_history_sends_input_peer_and_decodes_nested_response(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_history", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getHistory()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.offset_id = 90
        request.limit = 25
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.messages[0].id, response.messages[0].message,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getHistory")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "offset_id": 90, "offset_date": 0, "add_offset": 0,
            "limit": 25, "max_id": 0, "min_id": 0, "hash": 0})
        dump = '''{ messages
  messages: [ vector<0x00000000> (1)
    { message
      id: 89 [INT],
      message: "history result" [STRING]
    },
  ]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["get_history"][0]
            .get_setting("result"), ("messages", 89, "history result", None))

    def test_upload_get_file_round_trip_returns_bytes(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("upload_get_file", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_upload_getFile()
        request.location = TLRPC.TL_inputDocumentFileLocation()
        request.location.id = 77
        request.location.access_hash = -123456
        request.location.file_reference = b"ref"
        request.location.thumb_size = ""
        request.offset = 4096
        request.limit = 128 * 1024
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.kind, response.bytes,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check")
        self.assertEqual(effects[0]["method"], "upload.getFile")
        self.assertEqual(effects[0]["params"], {
            "location": {"kind": "document", "id": 77,
                "access_hash": "-123456", "file_reference": "cmVm",
                "thumb_size": ""}, "offset": 4096, "limit": 128 * 1024})
        dispatch(self.runtime, {"op": "request_result",
            "request_id": effects[0]["request_id"],
            "response": {"kind": "file", "bytes": {"__bytes__": "AQID/w=="}}})
        self.assertEqual(self.runtime._plugins["upload_get_file"][0]
            .get_setting("result"), ("file", b"\x01\x02\x03\xff", None))

    def test_upload_get_file_rejects_bad_limits(self):
        path = self.plugin("upload_get_file_invalid", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_upload_getFile()
        request.location = TLRPC.TL_inputDocumentFileLocation()
        request.location.id = 77
        request.location.access_hash = 42
        request.offset = 1
        try:
            send_request(request, lambda response, error: None)
        except ValueError as error:
            self.set_setting("error", str(error))
        return HookResult()
''')
        self.runtime.load(path)
        self.runtime.send_message(5, "check")
        self.assertEqual(self.runtime._plugins["upload_get_file_invalid"][0]
            .get_setting("error"),
            "upload.getFile offset and limit must be aligned to 1024 bytes")

    def test_delete_message_requests_build_and_deliver_results(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("delete_messages", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        basic = TLRPC.TL_messages_deleteMessages()
        basic.id.add(17)
        basic.revoke = False
        send_request(basic, self.on_result)
        channel = TLRPC.TL_channels_deleteMessages()
        channel.channel = TLRPC.TL_inputChannel(77, 123456)
        channel.id.add(19)
        send_request(channel, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.pts, response.pts_count,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual([item["method"] for item in effects], [
            "messages.deleteMessages", "channels.deleteMessages"])
        self.assertEqual(effects[0]["params"], {"id": [17], "revoke": False})
        self.assertEqual(effects[1]["params"], {"id": [19],
            "channel_id": 77, "access_hash": "123456"})
        with collect_effects():
            for item in effects:
                dispatch(self.runtime, {"op": "request_result",
                    "request_id": item["request_id"],
                    "response": {"pts": 50, "pts_count": 1}})
        self.assertEqual(self.runtime._plugins["delete_messages"][0]
            .get_setting("result"), (50, 1, None))

    def test_message_search_request_and_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("search_messages", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_search()
        request.peer = TLRPC.TL_inputPeerChat(88)
        request.q = "needle"
        request.limit = 20
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.messages[0].id, response.messages[0].message,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.search")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "chat", "id": 88, "access_hash": "0"},
            "q": "needle", "min_date": 0, "max_date": 0,
            "offset_id": 0, "add_offset": 0, "limit": 20,
            "max_id": 0, "min_id": 0, "hash": 0})
        dump = '''{ messages
  messages: [ vector<0x00000000> (1)
    { message
      id: 21 [INT],
      message: "needle found" [STRING]
    },
  ]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["search_messages"][0]
            .get_setting("result"), ("messages", 21, "needle found", None))

    def test_get_replies_request_and_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_replies", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getReplies()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.msg_id = 90
        request.offset_id = 80
        request.limit = 15
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.messages[0].id, response.messages[0].message,
            getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getReplies")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "msg_id": 90, "offset_id": 80, "offset_date": 0,
            "add_offset": 0, "limit": 15, "max_id": 0,
            "min_id": 0, "hash": 0})
        dump = '''{ messages
  messages: [ vector<0x00000000> (1)
    { message
      id: 79 [INT],
      message: "reply" [STRING]
    },
  ]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["get_replies"][0]
            .get_setting("result"), ("messages", 79, "reply", None))

    def test_get_dialogs_request_and_tl_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("get_dialogs", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_getDialogs()
        request.folder_id = 1
        request.offset_date = 100
        request.offset_id = 42
        request.offset_peer = TLRPC.TL_inputPeerUser(9, 123)
        request.limit = 20
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.dialogs[0].__tl_type__, getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.getDialogs")
        self.assertEqual(effects[0]["params"], {
            "folder_id": 1, "offset_date": 100, "offset_id": 42,
            "offset_peer": {"kind": "user", "id": 9, "access_hash": "123"},
            "limit": 20, "hash": 0})
        dump = '''{ dialogs
  dialogs: [ vector<0x00000000> (1)
    { dialog
      flags: 0 [FLAGS],
      peer: { peerUser
        user_id: 9 [LONG]
      },
      top_message: 42 [INT]
    },
  ],
  messages: [ vector<0x00000000> (0) ],
  chats: [ vector<0x00000000> (0) ],
  users: [ vector<0x00000000> (0) ]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["get_dialogs"][0]
            .get_setting("result"), ("dialogs", "dialog", None))

    def test_raw_send_message_request_applies_response_callback_shape(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("raw_send_message", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.message = "sent by raw TL"
        request.random_id = 123456789
        request.entities.add(TLRPC.TL_messageEntityBold(0, 4))
        request.reply_to = TLRPC.TL_inputReplyToMessage()
        request.reply_to.reply_to_msg_id = 40
        request.reply_to.top_msg_id = 30
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.updates[0].__tl_type__, getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.sendMessage")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "message": "sent by raw TL", "random_id": "123456789",
            "entities": [{"type": "bold", "offset": 0, "length": 4}],
            "reply_to_msg_id": 40, "top_msg_id": 30})
        dump = '''{ updates
  updates: [ vector<0x00000000> (1)
    { updateNewMessage
      message: { message
        id: 9 [INT],
        message: "sent by raw TL" [STRING]
      }
    },
  ],
  users: [ vector<0x00000000> (0) ],
  chats: [ vector<0x00000000> (0) ],
  date: 50 [INT],
  seq: 0 [INT]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["raw_send_message"][0]
            .get_setting("result"), ("updates", "updateNewMessage", None))

    def test_forward_messages_request_and_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("forward_messages", '''
from base_plugin import BasePlugin, HookResult
from client_utils import send_request
from java.lang import Integer, Long
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_messages_forwardMessages()
        request.from_peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.to_peer = TLRPC.TL_inputPeerChat(88)
        request.id.add(Integer(40))
        request.id.add(Integer(41))
        request.random_id.add(Long(123456789))
        request.random_id.add(Long(123456790))
        request.top_msg_id = 30
        request.drop_author = True
        send_request(request, self.on_result)
        return HookResult()
    def on_result(self, response, error):
        self.set_setting("result", (response.__tl_type__,
            response.updates[0].__tl_type__, getattr(error, "text", None)))
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(5, "check", {})
        self.assertEqual(effects[0]["method"], "messages.forwardMessages")
        self.assertEqual(effects[0]["params"], {
            "from_peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "to_peer": {"kind": "chat", "id": 88, "access_hash": "0"},
            "id": [40, 41], "random_id": ["123456789", "123456790"],
            "top_msg_id": 30, "drop_author": True,
            "drop_media_captions": False})
        dump = '''{ updates
  updates: [ vector<0x00000000> (1)
    { updateNewMessage
      message: { message
        id: 10 [INT],
        message: "forwarded" [STRING]
      }
    },
  ],
  users: [ vector<0x00000000> (0) ],
  chats: [ vector<0x00000000> (0) ],
  date: 50 [INT],
  seq: 0 [INT]
}'''
        with collect_effects():
            dispatch(self.runtime, {"op": "request_result",
                "request_id": effects[0]["request_id"],
                "response": {"__tl_dump__": dump}})
        self.assertEqual(self.runtime._plugins["forward_messages"][0]
            .get_setting("result"), ("updates", "updateNewMessage", None))

    def test_text_setting_click_callback_runs_in_plugin_scope(self):
        path = self.plugin("text_action", '''
from base_plugin import BasePlugin
from plugin_settings import set_setting
from ui.settings import Text
class Plugin(BasePlugin):
    def create_settings(self):
        return [Text(text="Plain"), Text(text="Run", on_click=self.clicked)]
    def clicked(self, view):
        set_setting(self.id, "clicked", view is None)
''')
        self.runtime.load(path)
        rows = self.runtime.settings("text_action")
        self.assertFalse(rows[0]["has_on_click"])
        self.assertTrue(rows[1]["has_on_click"])
        self.assertEqual(self.runtime.invoke_setting_action("text_action", 1), {"invoked": True})
        self.assertTrue(self.runtime._plugins["text_action"][0].get_setting("clicked"))
        self.assertEqual(self.runtime.invoke_setting_action("text_action", 0), {"invoked": False})
        with self.assertRaises(IndexError):
            self.runtime.invoke_setting_action("text_action", 2)
        with self.assertRaises(ValueError):
            self.runtime.invoke_setting_action("text_action", True)

    def test_edit_text_multiline_setting_and_max_length(self):
        path = self.plugin("multiline", '''
from base_plugin import BasePlugin
from ui.settings import EditText
class Plugin(BasePlugin):
    def create_settings(self):
        return [EditText(key="body", hint="Body", default="", multiline=True, max_length=8)]
''')
        self.runtime.load(path)
        row = self.runtime.settings("multiline")[0]
        self.assertTrue(row["multiline"])
        self.assertEqual(row["max_length"], 8)
        self.runtime.set_setting("multiline", "body", "first\n2")
        self.assertEqual(self.runtime.settings("multiline")[0]["value"], "first\n2")
        with self.assertRaises(ValueError):
            self.runtime.set_setting("multiline", "body", "too long text")

    def test_edit_text_mask_is_preserved_in_settings_description(self):
        path = self.plugin("masked", '''
from base_plugin import BasePlugin
from ui.settings import EditText
class Plugin(BasePlugin):
    def create_settings(self):
        return [EditText(key="code", hint="Code", default="AB", mask=r"[A-Z]{0,4}")]
''')
        self.runtime.load(path)
        row = self.runtime.settings("masked")[0]
        self.assertEqual(row["mask"], "[A-Z]{0,4}")

    def test_java_time_unit_namespace_is_available_to_plugins(self):
        path = self.plugin("android_api", '''
from base_plugin import BasePlugin
from java.util.concurrent import (ConcurrentHashMap, CountDownLatch, Executors,
    Semaphore, TimeUnit)
from java.util.concurrent.locks import ReentrantLock
from java.util.concurrent.atomic import AtomicInteger
class Plugin(BasePlugin):
    def on_plugin_load(self):
        counter = AtomicInteger()
        latch = CountDownLatch(1)
        semaphore = Semaphore(1)
        cache = ConcurrentHashMap()
        lock = ReentrantLock()
        latch.countDown()
        self.latch_released = latch.await_(0, TimeUnit.MILLISECONDS)
        self.semaphore_permits = semaphore.availablePermits()
        with lock:
            self.cached_value = cache.computeIfAbsent("sdk", lambda key: key.upper())
        executor = Executors.newSingleThreadExecutor()
        try:
            self.interval_ms = executor.submit(
                lambda: (counter.incrementAndGet(),
                    TimeUnit.SECONDS.toMillis(2))[1]).get(1, TimeUnit.SECONDS)
        finally:
            executor.shutdown()
            executor.awaitTermination(1, TimeUnit.SECONDS)
        self.atomic_value = counter.get()
''')
        self.runtime.load(path)
        plugin = self.runtime._plugins["android_api"][0]
        self.assertEqual(plugin.interval_ms, 2000)
        self.assertEqual(plugin.atomic_value, 1)
        self.assertTrue(plugin.latch_released)
        self.assertEqual(plugin.semaphore_permits, 1)
        self.assertEqual(plugin.cached_value, "SDK")

    def test_registered_update_and_request_hooks_are_dispatched_in_priority_order(self):
        path = self.plugin("event_hooks", '''
from base_plugin import BasePlugin, HookResult
from client_utils import get_selected_account
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_hook("TL_update", match_substring=True, priority=4)
        self.add_hook("TL_messages_sendMessage", priority=2)
    def on_update_hook(self, update_name, account, update):
        assert get_selected_account() == account
        update.seen = update_name
        return HookResult(update=update)
    def pre_request_hook(self, request_name, account, request):
        request["account"] = get_selected_account()
        return HookResult(request=request)
''')
        self.runtime.load(path)
        updates = self.runtime.dispatch_event_hook(
            "update", "TL_updateNewMessage", 3, {"message": "hello"})
        self.assertEqual(updates["plugins"], ["event_hooks"])
        self.assertEqual(updates["update"]["seen"], "TL_updateNewMessage")
        request = self.runtime.dispatch_event_hook(
            "pre_request", "TL_messages_sendMessage", 6, {})
        self.assertEqual(request["request"]["account"], 6)
        with self.assertRaises(ValueError):
            self.runtime.dispatch_event_hook("unknown", "x", 0, {})

    def test_update_hook_receives_tl_dump_as_attribute_object(self):
        path = self.plugin("update_dump", '''
from base_plugin import BasePlugin, HookResult
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_hook("TL_updateNewMessage")
    def on_update_hook(self, name, account, update):
        self.set_setting("seen", (name, account, update.__tl_dump__,
            update.message.id, update.message.message))
        return HookResult()
''')
        self.runtime.load(path)
        dump = '''{ updateNewMessage
  message: { message
    id: 42 [INT],
    message: "hello" [STRING]
  }
}'''
        result = self.runtime.dispatch_event_hook("update", "TL_updateNewMessage", 2,
            {"__tl_dump__": dump})
        self.assertEqual(result["plugins"], ["update_dump"])
        self.assertEqual(self.runtime._plugins["update_dump"][0].get_setting("seen"),
            ("TL_updateNewMessage", 2,
                dump,
                42, "hello"))

    def test_updates_hook_decodes_nested_tl_vectors(self):
        path = self.plugin("updates_dump", '''
from base_plugin import BasePlugin, HookResult
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_hook("TL_updates")
    def on_updates_hook(self, name, account, updates):
        self.set_setting("first", (updates.__tl_type__,
            updates.updates[0].__tl_type__,
            updates.updates[0].message.id,
            updates.updates[0].message.message))
        return HookResult()
''')
        self.runtime.load(path)
        dump = '''{ updates
  updates: [ vector<0x00000000> (1)
    { updateNewMessage
      message: { message
        id: 17 [INT],
        message: "from update container" [STRING]
      },
      pts: 18 [INT],
      pts_count: 1 [INT]
    },
  ],
  users: [ vector<0x00000000> (0) ],
  chats: [ vector<0x00000000> (0) ],
  date: 19 [INT],
  seq: 20 [INT]
}'''
        result = self.runtime.dispatch_event_hook("updates", "TL_updates", 4,
            {"__tl_dump__": dump})
        self.assertEqual(result["plugins"], ["updates_dump"])
        self.assertEqual(self.runtime._plugins["updates_dump"][0].get_setting("first"),
            ("updates", "updateNewMessage", 17, "from update container"))

    def test_event_hook_cancel_and_modify_final_stop_chain(self):
        first = self.plugin("first", '''
from base_plugin import BasePlugin, HookResult, HookStrategy
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_hook("TL_messages_sendMessage", priority=10)
    def pre_request_hook(self, name, account, request):
        request["value"] = 1
        return HookResult(strategy=HookStrategy.MODIFY_FINAL, request=request)
''')
        second = self.plugin("second", '''
from base_plugin import BasePlugin, HookResult
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_hook("TL_messages_sendMessage")
    def pre_request_hook(self, name, account, request):
        request["value"] = 2
        return HookResult(request=request)
''')
        self.runtime.load(first)
        self.runtime.load(second)
        result = self.runtime.dispatch_event_hook(
            "pre_request", "TL_messages_sendMessage", 0, {})
        self.assertEqual(result["request"], {"value": 1})
        self.assertEqual(result["plugins"], ["first"])

    def test_request_hooks_receive_objects_and_modify_rpc_bridge_payloads(self):
        path = self.plugin("rpc_event_hooks", '''
from base_plugin import BasePlugin, HookResult, HookStrategy
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_hook("TL_channels_getFullChannel")
    def pre_request_hook(self, name, account, request):
        request.channel_id = 78
        request.access_hash += 1
        return HookResult(strategy=HookStrategy.MODIFY, request=request)
    def post_request_hook(self, name, account, response, error):
        self.set_setting("post_error", getattr(error, "text", None))
        response.full_chat.participants_count += 1
        return HookResult(strategy=HookStrategy.MODIFY, response=response)
''')
        self.runtime.load(path)
        before = self.runtime.dispatch_event_hook("pre_request",
            "TL_channels_getFullChannel", 3,
            {"method": "channels.getFullChannel", "params": {
                "channel_id": 77, "access_hash": "456"}})
        self.assertEqual(before["request"], {"method": "channels.getFullChannel",
            "params": {"channel_id": 78, "access_hash": "457"}})
        after = self.runtime.dispatch_event_hook("post_request",
            "TL_channels_getFullChannel", 3,
            {"__mtp_response__": {"full_chat": {
                "participants_count": 100}}}, error=None)
        self.assertEqual(after["response"], {"full_chat": {
            "participants_count": 101}})
        self.assertIsNone(self.runtime._plugins["rpc_event_hooks"][0]
            .get_setting("post_error"))

    def test_post_request_hook_decodes_generated_tl_response(self):
        path = self.plugin("tl_response_hook", '''
from base_plugin import BasePlugin, HookResult
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_hook("TL_messages_getHistory")
    def post_request_hook(self, name, account, response, error):
        self.set_setting("observed", [getattr(response, "__tl_type__"),
            response.messages[0].message])
        return HookResult(response=response)
''')
        self.runtime.load(path)
        dump = '''{ messages
  messages: [ vector<0x00000000> (1)
    { message
      id: 42 [INT],
      message: "hello" [STRING]
    },
  ]
}'''
        result = self.runtime.dispatch_event_hook("post_request",
            "TL_messages_getHistory", 2, {"__tl_dump__": dump})
        self.assertEqual(result["response"]["__tl_type__"], "messages")
        self.assertEqual(self.runtime._plugins["tl_response_hook"][0]
            .get_setting("observed"), ["messages", "hello"])

    def test_pre_request_cancel_drops_pending_request_callback(self):
        from desktop_effects import collect_effects
        from worker import dispatch
        path = self.plugin("cancel_rpc", '''
from base_plugin import BasePlugin, HookResult, HookStrategy
from client_utils import get_messages_controller, send_request
from org.telegram.tgnet import TLRPC
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()
        self.add_hook("TL_channels_getFullChannel")
    def on_send_message_hook(self, account, params):
        request = TLRPC.TL_channels_getFullChannel()
        request.channel = get_messages_controller().getInputChannel(77)
        send_request(request, lambda response, error: None)
        return HookResult(strategy=HookStrategy.CANCEL)
    def pre_request_hook(self, name, account, request):
        return HookResult(strategy=HookStrategy.CANCEL)
''')
        self.runtime.load(path)
        with collect_effects() as effects:
            self.runtime.send_message(4, ".members", {"dialog_id": -77,
                "chat": {"id": 77, "is_channel": True,
                    "access_hash": "456"}})
        request_id = effects[0]["request_id"]
        pre = dispatch(self.runtime, {"op": "plugin_hook",
            "kind": "pre_request", "event_name": "TL_channels_getFullChannel",
            "account": 4, "payload": {"method": "channels.getFullChannel",
                "params": {"channel_id": 77, "access_hash": "456"}}})
        self.assertTrue(pre["cancelled"])
        self.assertEqual(dispatch(self.runtime, {"op": "cancel_request",
            "request_id": request_id}), {"cancelled": True})
        self.assertEqual(dispatch(self.runtime, {"op": "request_result",
            "request_id": request_id, "response": {"full_chat": {
                "participants_count": 999}}}), {"delivered": False})

    def test_menu_registration_order_callbacks_and_removal(self):
        path = self.plugin("menus", '''
from base_plugin import BasePlugin, MenuItemData, MenuItemType
from client_utils import get_selected_account
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.item_id = self.add_menu_item(MenuItemData(
            MenuItemType.CHAT_ACTION_MENU, "Export", self.on_click,
            item_id="export", priority=5, on_long_click=self.on_long_click))
    def on_click(self, context):
        self.set_setting("last_account", get_selected_account())
        return {"dialog_id": context["dialog_id"]}
    def on_long_click(self, context):
        return "long"
''')
        self.runtime.load(path)
        rows = self.runtime.menu_items("chat_action_menu")
        self.assertEqual(rows[0]["item_id"], "export")
        self.assertTrue(rows[0]["has_long_click"])
        clicked = self.runtime.invoke_menu_item("menus", "export",
            {"account": 4, "dialog_id": 55})
        self.assertEqual(clicked, {"invoked": True, "result": {"dialog_id": 55}})
        self.assertEqual(self.runtime._plugins["menus"][0].get_setting("last_account"), 4)
        long_clicked = self.runtime.invoke_menu_item("menus", "export", {}, True)
        self.assertEqual(long_clicked["result"], "long")
        plugin = self.runtime._plugins["menus"][0]
        self.assertTrue(plugin.remove_menu_item("export"))
        self.assertFalse(plugin.remove_menu_item("export"))
        self.assertEqual(self.runtime.menu_items(), [])

    def test_menu_callback_scopes_account_and_active_peer_for_android_helpers(self):
        path = self.plugin("menu_peer_scope", '''
from base_plugin import BasePlugin, MenuItemData, MenuItemType
from client_utils import get_last_fragment, get_messages_controller
from org.telegram.ui.ActionBar import Theme
from ui.alert import AlertDialogBuilder
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_menu_item(MenuItemData(
            MenuItemType.CHAT_ACTION_MENU, "Inspect", self.on_click,
            item_id="inspect"))
    def on_click(self, context):
        fragment = get_last_fragment()
        chat = get_messages_controller().getChat(77)
        dialog = AlertDialogBuilder(fragment.getParentActivity())
        dialog.set_title("LinkKit")
        dialog.set_items(["Copy link"], lambda *_: None)
        dialog.show()
        try:
            Theme.getColor(Theme.key_dialogBackground)
        except NotImplementedError:
            pass
        return {
            "account": fragment.account,
            "dialog_id": fragment.getDialogId(),
            "topic_id": fragment.getTopicId(),
            "chat_title": getattr(chat, "title", None),
            "parent_context": bool(fragment.getParentActivity()),
        }
''')
        self.runtime.set_selected_account(1)
        self.runtime.load(path)
        context = {
            "account": 4,
            "dialog_id": -77,
            "topic_id": 9,
            "self_user_id": 501,
            "chat": {"id": 77, "title": "Active chat", "is_channel": True,
                "access_hash": 456, "megagroup": True},
        }
        from desktop_effects import collect_effects
        with collect_effects() as effects:
            result = self.runtime.invoke_menu_item("menu_peer_scope", "inspect",
                context)
        self.assertEqual(result["result"], {
            "account": 4,
            "dialog_id": -77,
            "topic_id": 9,
            "chat_title": "Active chat",
            "parent_context": True,
        })
        self.assertEqual(effects[0]["type"], "alert_dialog")
        self.assertEqual(effects[0]["title"], "LinkKit")

    def test_plugin_can_track_menu_item_ids_in_its_own_list(self):
        path = self.plugin("menu_id_list", '''
from base_plugin import BasePlugin, MenuItemData, MenuItemType
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self._menu_items = []
        self._menu_items.append(self.add_menu_item(MenuItemData(
            MenuItemType.CHAT_ACTION_MENU, "Tracked", self.on_click)))
    def on_plugin_unload(self):
        for item_id in self._menu_items:
            self.remove_menu_item(item_id)
    def on_click(self, context): return None
''')
        self.runtime.load(path)
        self.assertEqual([item["text"] for item in
            self.runtime.menu_items("chat_action_menu")], ["Tracked"])
        plugin = self.runtime._plugins["menu_id_list"][0]
        self.assertIsInstance(plugin._menu_items, list)
        self.runtime.unload("menu_id_list")
        self.assertEqual(self.runtime.menu_items(), [])

    def test_message_menu_receives_desktop_message_proxy(self):
        path = self.plugin("message_menu", '''
from base_plugin import BasePlugin, MenuItemData, MenuItemType
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_menu_item(MenuItemData(
            MenuItemType.MESSAGE_CONTEXT_MENU, "Inspect", self.on_click,
            item_id="inspect"))
    def on_click(self, context):
        message = context["message"]
        return {
            "id": message.getId(),
            "text": message.messageText,
            "owner_text": message.messageOwner.message,
            "dialog_id": message.getDialogId(),
            "sender_id": message.getFromId(),
            "outgoing": message.isOutOwner(),
            "service": message.isService(),
            "media_empty": message.isMediaEmpty(),
        }
''')
        self.runtime.load(path)
        result = self.runtime.invoke_menu_item("message_menu", "inspect", {
            "account": 2,
            "message": {
                "id": 88,
                "text": "hello",
                "dialog_id": -123,
                "from_id": 9,
                "date": 1_800_000_000,
                "out": True,
                "service": False,
                "has_media": True,
            },
        })
        self.assertEqual(result, {"invoked": True, "result": {
            "id": 88,
            "text": "hello",
            "owner_text": "hello",
            "dialog_id": -123,
            "sender_id": 9,
            "outgoing": True,
            "service": False,
            "media_empty": False,
        }})

    def test_new_message_notification_wraps_desktop_message(self):
        path = self.plugin("new_message_notification", '''
from base_plugin import BasePlugin
from android_telegram import NotificationCenter
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.received = []
        self.center = NotificationCenter.getInstance(3)
        self.observer = self.center.createObserversGroup(self)
        self.observer.add(NotificationCenter._id("didReceiveNewMessages"))
    def didReceivedNotification(self, notification_id, account, args):
        messages = args[1]
        message = messages.get(0)
        self.received.append((args[0], messages.size(), message.getId(), message.getDate(),
            message.getDialogId(), message.getFromId(), message.isOut(),
            message.messageOwner.grouped_id, message.getReplyToMsgId()))
''')
        self.runtime.load(path)
        self.runtime.dispatch_notification("didReceiveNewMessages", 3, [
            -123,
            [{"id": 88, "dialog_id": -123, "from_id": 9,
                "date": 1800000000, "text": "hello", "out": False,
                "grouped_id": 77, "reply_to_msg_id": 12}],
            False,
        ])
        plugin = self.runtime._plugins["new_message_notification"][0]
        self.assertEqual(plugin.received, [
            (-123, 1, 88, 1800000000, -123, 9, False, 77, 12)])

    def test_menu_condition_filters_callbacks_safely(self):
        path = self.plugin("conditional_menu", '''
from base_plugin import BasePlugin, MenuItemData, MenuItemType
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_menu_item(MenuItemData(
            MenuItemType.MESSAGE_CONTEXT_MENU, "Only media", self.on_click,
            item_id="media", condition="has_media == true && message.id > 10"))
    def on_click(self, context):
        return "visible"
''')
        self.runtime.load(path)
        self.assertEqual(self.runtime.menu_items("message_context_menu", {
            "has_media": False, "message": {"id": 11}}), [])
        self.assertEqual(len(self.runtime.menu_items("message_context_menu", {
            "has_media": True, "message": {"id": 11}})), 1)
        self.assertEqual(self.runtime.invoke_menu_item("conditional_menu", "media", {
            "has_media": True, "message": {"id": 11}}),
            {"invoked": True, "result": "visible"})
        self.assertEqual(self.runtime.invoke_menu_item("conditional_menu", "media", {
            "has_media": False, "message": {"id": 11}}),
            {"invoked": False, "hidden": True})
        self.assertEqual(self.runtime.invoke_menu_item("conditional_menu", "media", {
            "has_media": True, "message": {"id": 10}}),
            {"invoked": False, "hidden": True})

    def test_unsupported_menu_condition_is_hidden(self):
        path = self.plugin("unsupported_condition", '''
from base_plugin import BasePlugin, MenuItemData, MenuItemType
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.add_menu_item(MenuItemData(
            MenuItemType.MESSAGE_CONTEXT_MENU, "Unsupported", self.on_click,
            item_id="unsupported", condition="someBean.doWork()"))
    def on_click(self, context):
        return "must not run"
''')
        self.runtime.load(path)
        self.assertEqual(self.runtime.menu_items("message_context_menu", {}), [])


if __name__ == "__main__":
    unittest.main()
