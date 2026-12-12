import unittest
from concurrent.futures import CancelledError

from client_utils import RequestCallback, account_scope, edit_message, get_account_instance, get_client, get_hook_account, get_send_messages_helper, run_on_queue, send_audio, send_document, send_message, send_photo, send_text, send_video
from desktop_effects import collect_effects
from text_formatting import parse_text


class ClientUtilsTests(unittest.TestCase):
    class MessageProxy:
        _data = {"account": 4}

        def getId(self):
            return 91

        def getDialogId(self):
            return -42

    def test_request_callback_is_one_shot_account_scoped_and_cancellable(self):
        calls = []
        callback = RequestCallback(lambda response, error: calls.append(
            (response, error, get_hook_account())), account=7)
        with account_scope(3):
            callback.run("response", None)
            callback.run("duplicate", None)
        self.assertEqual(calls, [("response", None, 7)])
        self.assertFalse(callback.cancel())
        self.assertFalse(callback.cancel())

    def test_send_messages_helper_uses_account_bound_desktop_bridge(self):
        helper = get_send_messages_helper(4)
        self.assertIs(helper, get_send_messages_helper(4))
        self.assertIs(helper, get_account_instance(4).getSendMessagesHelper())
        self.assertEqual(helper.account, 4)
        with collect_effects() as effects:
            helper.sendMessage({"peer": -42, "message": "from helper"})
        self.assertEqual(effects, [{"type": "send_message", "account": 4,
            "peer": -42, "text": "from helper", "entities": [],
            "notify": True}])

        with collect_effects() as client_effects:
            get_client(7).get_send_messages_helper().sendMessage(
                {"peer": 55, "message": "bound client"})
        self.assertEqual(client_effects[0]["account"], 7)

    def test_request_callback_logs_plugin_exceptions_without_escaping(self):
        from unittest.mock import patch
        def fail(_response, _error):
            raise RuntimeError("callback failure")
        callback = RequestCallback(fail)
        with patch("log_utils.get_logger") as logger:
            callback.run(None, None)
        logger.return_value.exception.assert_called_once()

    def test_edit_message_formats_text_and_uses_message_account(self):
        with collect_effects() as effects:
            edit_message(self.MessageProxy(), "<b>edited</b>", None, False, "HTML")
        self.assertEqual(effects[0], {
            "type": "edit_message", "account": 4, "peer": -42,
            "message_id": 91, "text": "edited",
            "entities": [{"type": "tag_set", "offset": 0, "length": 6,
                "tags": [{"type": "bold"}]}],
            "file_path": None, "with_spoiler": False})

    def test_edit_message_can_replace_media_without_changing_caption(self):
        with collect_effects() as effects:
            edit_message(self.MessageProxy(), file_path="/tmp/new.jpg",
                with_spoiler=True, account=7)
        self.assertEqual(effects[0]["account"], 7)
        self.assertIsNone(effects[0]["text"])
        self.assertEqual(effects[0]["file_path"], "/tmp/new.jpg")
        self.assertTrue(effects[0]["with_spoiler"])

    def test_edit_message_rejects_non_desktop_objects(self):
        with self.assertRaises(TypeError):
            edit_message(object(), text="edited")

    def test_send_document_uses_native_file_effect(self):
        with collect_effects() as effects:
            self.assertIsNone(send_document(-42, r"C:\\tmp\\file.bin",
                caption="file", account=2))
        self.assertEqual(effects, [{"type": "send_media", "media_type": "document",
            "account": 2, "peer": -42, "path": r"C:\\tmp\\file.bin",
            "caption": "file", "entities": [], "hasMediaSpoilers": False,
            "notify": True}])

    def test_bound_client_sends_document_with_its_account(self):
        with collect_effects() as effects:
            get_client(3).send_document(42, "/tmp/file", caption="x")
        self.assertEqual(effects[0]["account"], 3)

    def test_send_photo_supports_html_high_quality_and_reply_options(self):
        with collect_effects() as effects:
            send_photo(42, "/tmp/photo.jpg", caption="<b>hi</b>",
                high_quality=True, parse_mode="HTML", replyToMsg=8,
                notify=False)
        self.assertEqual(effects, [{"type": "send_media", "media_type": "photo",
            "account": None, "peer": 42, "path": "/tmp/photo.jpg",
            "caption": "hi", "entities": [{"type": "tag_set", "offset": 0,
                "length": 2, "tags": [{"type": "bold"}]}],
            "high_quality": True, "hasMediaSpoilers": False,
            "replyToMsg": 8, "notify": False}])

    def test_send_video_and_audio_choose_media_types(self):
        with collect_effects() as effects:
            send_video(42, "/tmp/video.mp4", caption="v")
            send_audio(42, "/tmp/audio.mp3", caption="a")
        self.assertEqual([effect["media_type"] for effect in effects],
            ["video", "audio"])

    def test_send_document_validates_input_and_rejects_unknown_options(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_document(True, "/tmp/file")
            with self.assertRaises(NotImplementedError):
                send_document(1, "/tmp/file", thumbnail="/tmp/thumb.jpg")

    def test_send_text_emits_account_bound_native_effect(self):
        with collect_effects() as effects, account_scope(7):
            self.assertIsNone(send_text(-42, "hello"))
        self.assertEqual(effects, [{
            "type": "send_message", "account": 7, "peer": -42,
            "text": "hello", "entities": [], "notify": True}])

    def test_send_text_can_disable_web_page_preview(self):
        with collect_effects() as effects:
            send_text(42, "https://example.test", searchLinks=False)
        self.assertEqual(effects, [{
            "type": "send_message", "account": None, "peer": 42,
            "text": "https://example.test", "entities": [], "notify": True,
            "searchLinks": False}])
        with collect_effects():
            with self.assertRaises(TypeError):
                send_text(42, "text", searchLinks=0)

    def test_account_client_uses_its_bound_account(self):
        with collect_effects() as effects:
            get_client(3).send_text(12, "hello")
        self.assertEqual(effects[0]["account"], 3)

    def test_base_plugin_client_binds_account_for_sdk_helpers(self):
        import tempfile
        from pathlib import Path
        from runtime import PluginRuntime

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bound_client.plugin"
            path.write_text('''
__id__ = "bound_client"
__name__ = "Bound Client"
from base_plugin import BasePlugin, HookResult
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        self.client(account).send_text(params.peer, "from bound client")
        return HookResult()
''', encoding="utf-8")
            runtime = PluginRuntime()
            try:
                runtime.load(path)
                with collect_effects() as effects:
                    runtime.send_message(7, "trigger", {"dialog_id": 123})
                self.assertEqual(effects, [{"type": "send_message",
                    "account": 7, "peer": 123, "text": "from bound client",
                    "entities": [], "notify": True}])
            finally:
                runtime.close()

    def test_send_message_dictionary_maps_text_and_options(self):
        with collect_effects() as effects:
            send_message({"peer": -42, "message": "hello", "replyToMsg": 9,
                "notify": False, "scheduleDate": 1800000000,
                "stars": 15, "quick_reply_shortcut_id": 4}, account=2)
        self.assertEqual(effects, [{
            "type": "send_message", "account": 2, "peer": -42,
            "text": "hello", "entities": [], "replyToMsg": 9,
            "notify": False, "scheduleDate": 1800000000,
            "stars": 15, "quick_reply_shortcut_id": 4}])

    def test_send_message_rejects_media_and_unknown_desktop_params(self):
        with collect_effects():
            with self.assertRaises(NotImplementedError):
                send_message({"peer": -42, "message": "hello", "unknown": object()})

    def test_send_message_maps_local_photo_media_fields(self):
        with collect_effects() as effects:
            send_message({"peer": 42, "message": "<b>cap</b>",
                "photo": True, "path": "/tmp/photo.jpg",
                "sendingHighQuality": True, "hasMediaSpoilers": True,
                "ttl": 10, "replyToMsg": 7, "stars": 15,
                "quick_reply_shortcut_id": 4, "invert_media": True},
                parse_mode="HTML")
        self.assertEqual(effects[0], {
            "type": "send_media", "media_type": "photo", "account": None,
            "peer": 42, "path": "/tmp/photo.jpg", "caption": "cap",
            "entities": [{"type": "tag_set", "offset": 0, "length": 3,
                "tags": [{"type": "bold"}]}], "high_quality": True,
            "hasMediaSpoilers": True, "replyToMsg": 7, "notify": True,
            "ttl": 10, "stars": 15, "quick_reply_shortcut_id": 4,
            "invert_media": True})

    def test_send_media_supports_inline_reply_markup(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC
        markup = TLRPC.TL_replyInlineMarkup()
        row = TLRPC.TL_keyboardInlineButtonRow()
        button = TLRPC.TL_keyboardInlineButton(
            "Open", TLRPC.TL_inlineButtonTypeUrl("https://example.test"))
        row.buttons.add(button)
        markup.rows.add(row)

        with collect_effects() as effects:
            send_photo(42, "/tmp/photo.jpg", caption="photo",
                replyMarkup=markup)

        self.assertEqual(effects[0]["reply_markup"], {
            "kind": "inline", "rows": [[{
                "text": "Open", "kind": "url",
                "url": "https://example.test"}]]})

    def test_send_option_values_are_validated(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_message({"peer": 1, "message": "x", "stars": True})
            with self.assertRaises(TypeError):
                send_message({"peer": 1, "message": "x",
                    "quick_reply_shortcut_id": -1})
            with self.assertRaises(TypeError):
                send_photo(1, "/tmp/photo.jpg", invert_media=1)

    def test_send_message_rejects_media_objects_without_local_path(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_message({"peer": 42, "photo": object(), "caption": "x"})
            with self.assertRaises(TypeError):
                send_message({"peer": 42, "message": "x", "replyMarkup": object()})

    def test_send_message_serializes_inline_keyboard_markup(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC
        markup = TLRPC.TL_replyInlineMarkup()
        row = TLRPC.TL_keyboardInlineButtonRow()
        url = TLRPC.TL_keyboardInlineButton()
        url.text = "Open"
        url.type = TLRPC.TL_inlineButtonTypeUrl("https://example.test")
        callback = TLRPC.TL_keyboardInlineButton()
        callback.text = "Ping"
        callback.type = TLRPC.TL_inlineButtonTypeCallback(b"ping")
        row.buttons.add(url)
        row.buttons.add(callback)
        markup.rows.add(row)
        with collect_effects() as effects:
            send_message({"peer": 42, "message": "Choose", "replyMarkup": markup})
        self.assertEqual(effects[0]["reply_markup"], {
            "kind": "inline", "rows": [[
                {"text": "Open", "kind": "url", "url": "https://example.test"},
                {"text": "Ping", "kind": "callback", "data": "cGluZw==",
                    "requires_password": False}]]})

    def test_send_message_serializes_all_supported_inline_button_types(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC
        types = [
            TLRPC.TL_inlineButtonTypeUrlAuth(
                "https://auth.example", "Continue", 7),
            TLRPC.TL_inlineButtonTypeWebView("https://web.example"),
            TLRPC.TL_inlineButtonTypeCallback(b"secret", True),
            TLRPC.TL_inlineButtonTypeGame(),
            TLRPC.TL_inlineButtonTypeBuy(),
            TLRPC.TL_inlineButtonTypeSwitchInline("find", True),
            TLRPC.TL_inlineButtonTypeUserProfile(12345),
            TLRPC.TL_inlineButtonTypeCopy("copy me"),
            TLRPC.TL_inlineButtonTypeDisabled(),
        ]
        types[5].peer_types.add(TLRPC.TL_inlineQueryPeerTypeChat())
        markup = TLRPC.TL_replyInlineMarkup()
        for index, button_type in enumerate(types):
            row = TLRPC.TL_keyboardInlineButtonRow()
            button = TLRPC.TL_keyboardInlineButton(f"Button {index}", button_type)
            if index == 2:
                button.style = TLRPC.TL_keyboardButtonStyle()
                button.style.bg_success = True
                button.style.icon = 987654
            row.buttons.add(button)
            markup.rows.add(row)
        with collect_effects() as effects:
            send_message({"peer": 42, "message": "Choose", "replyMarkup": markup})
        self.assertEqual(effects[0]["reply_markup"]["rows"], [
            [{"text": "Button 0", "kind": "url_auth", "url": "https://auth.example",
                "fwd_text": "Continue", "button_id": 7}],
            [{"text": "Button 1", "kind": "webview", "url": "https://web.example"}],
            [{"text": "Button 2", "kind": "callback", "data": "c2VjcmV0",
                "requires_password": True, "bg_primary": False, "bg_danger": False,
                "bg_success": True, "icon": "987654", "styled": True}],
            [{"text": "Button 3", "kind": "game"}],
            [{"text": "Button 4", "kind": "buy"}],
            [{"text": "Button 5", "kind": "switch_inline", "query": "find",
                "same_peer": True, "peer_types": ["chat"]}],
            [{"text": "Button 6", "kind": "user_profile", "user_id": "12345"}],
            [{"text": "Button 7", "kind": "copy", "copy_text": "copy me"}],
            [{"text": "Button 8", "kind": "disabled"}],
        ])

    def test_send_text_rejects_unsupported_or_invalid_arguments(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_text(True, "hello")
            with self.assertRaises(TypeError):
                send_text(1, 123)
            with self.assertRaises(ValueError):
                send_text(1, "")
            with self.assertRaises(ValueError):
                send_text(1, "hello", parse_mode="invalid")
            with self.assertRaises(NotImplementedError):
                send_text(1, "hello", disable_web_page_preview=True)

    def test_send_text_markdown_and_reply_options_are_translated(self):
        with collect_effects() as effects, account_scope(7):
            send_text(-42, "**Hi** _you_", parse_mode="Markdown",
                account=7, replyToMsg=99, notify=False)
        self.assertEqual(effects[0], {
            "type": "send_message", "account": 7, "peer": -42,
            "text": "Hi you",
            "entities": [
                {"type": "tag_set", "offset": 0, "length": 2,
                    "tags": [{"type": "bold"}]},
                {"type": "tag_set", "offset": 3, "length": 3,
                    "tags": [{"type": "italic"}]}],
            "replyToMsg": 99, "notify": False})

    def test_html_formatter_uses_telegram_utf16_offsets(self):
        self.assertEqual(parse_text("<b>A &amp; 😀</b>", "HTML"), {
            "message": "A & 😀",
            "entities": [{"type": "tag_set", "offset": 0, "length": 6,
                "tags": [{"type": "bold"}]}]})

    def test_nested_html_styles_are_segmented_without_losing_outer_format(self):
        self.assertEqual(parse_text("<b>ab<i>cd</i>e</b>", "HTML"), {
            "message": "abcde",
            "entities": [
                {"type": "tag_set", "offset": 0, "length": 2,
                    "tags": [{"type": "bold"}]},
                {"type": "tag_set", "offset": 2, "length": 2,
                    "tags": [{"type": "bold"}, {"type": "italic"}]},
                {"type": "tag_set", "offset": 4, "length": 1,
                    "tags": [{"type": "bold"}]}]})

    def test_markdown_links_and_custom_emoji_keep_their_payloads(self):
        self.assertEqual(parse_text(
            "[site](https://example.test) ![x](tg://emoji?id=42)", "Markdown"), {
                "message": "site x",
                "entities": [
                    {"type": "tag_set", "offset": 0, "length": 4,
                        "tags": [{"type": "text_link", "url": "https://example.test"}]},
                    {"type": "custom_emoji", "offset": 5, "length": 1,
                        "document_id": 42}]})

    def test_queue_captures_plugin_account_context(self):
        with account_scope(7):
            future = run_on_queue(get_hook_account)
        self.assertEqual(future.result(timeout=2), 7)

    def test_delayed_queue_captures_plugin_account_context(self):
        with account_scope(12):
            future = run_on_queue(get_hook_account, delay=10)
        self.assertEqual(future.result(timeout=2), 12)

    def test_queue_context_does_not_leak_between_callbacks(self):
        with account_scope(19):
            captured = run_on_queue(get_hook_account)
        self.assertEqual(captured.result(timeout=2), 19)
        self.assertIsNone(run_on_queue(get_hook_account).result(timeout=2))

    def test_delayed_queue_future_can_be_cancelled_before_dispatch(self):
        called = []
        future = run_on_queue(lambda: called.append(True), delay=100)
        self.assertTrue(future.cancel())
        with self.assertRaises(CancelledError):
            future.result(timeout=2)
        self.assertEqual(called, [])

    def test_queue_validates_callback_queue_and_delay(self):
        with self.assertRaises(TypeError):
            run_on_queue(None)
        with self.assertRaises(ValueError):
            run_on_queue(lambda: None, queue_name="")
        with self.assertRaises(TypeError):
            run_on_queue(lambda: None, delay=True)
        with self.assertRaises(ValueError):
            run_on_queue(lambda: None, delay=float("inf"))

    def test_contacts_controller_reports_membership_and_loading_state(self):
        from unittest.mock import patch
        from android_telegram import ContactsController
        contexts = {22: {"contacts": [{"user_id": 101}, {"user_id": 202}],
            "contacts_loaded": False, "contacts_loading": True}}
        with patch("client_utils._account_contexts", contexts):
            controller = ContactsController.getInstance(22)
            self.assertTrue(controller.isContact(101))
            self.assertTrue(controller.isContact(202.0))
            self.assertFalse(controller.isContact(303))
            self.assertFalse(controller.isContact(True))
            self.assertTrue(controller.isLoadingContacts())
            contexts[22]["contacts_loading"] = False
            self.assertFalse(controller.isLoadingContacts())


if __name__ == "__main__":
    unittest.main()
