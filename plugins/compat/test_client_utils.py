import unittest
from concurrent.futures import CancelledError

from client_utils import account_scope, get_hook_account, run_on_queue


class ClientUtilsTests(unittest.TestCase):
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
