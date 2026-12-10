import unittest
from concurrent.futures import CancelledError

from client_utils import account_scope, get_client, get_hook_account, run_on_queue, send_text
from desktop_effects import collect_effects


class ClientUtilsTests(unittest.TestCase):
    def test_send_text_emits_account_bound_native_effect(self):
        with collect_effects() as effects, account_scope(7):
            self.assertIsNone(send_text(-42, "hello"))
        self.assertEqual(effects, [{
            "type": "send_text", "account": 7, "peer": -42, "text": "hello"}])

    def test_account_client_uses_its_bound_account(self):
        with collect_effects() as effects:
            get_client(3).send_text(12, "hello")
        self.assertEqual(effects[0]["account"], 3)

    def test_send_text_rejects_unsupported_or_invalid_arguments(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_text(True, "hello")
            with self.assertRaises(TypeError):
                send_text(1, 123)
            with self.assertRaises(ValueError):
                send_text(1, "")
            with self.assertRaises(NotImplementedError):
                send_text(1, "hello", parse_mode="html")
            with self.assertRaises(NotImplementedError):
                send_text(1, "hello", disable_web_page_preview=True)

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


if __name__ == "__main__":
    unittest.main()
