import threading
import unittest

from android_utils import copy_to_clipboard, run_on_ui_thread


class AndroidUtilsTests(unittest.TestCase):
    def test_ui_thread_zero_delay_preserves_synchronous_result(self):
        self.assertEqual(run_on_ui_thread(lambda: "done"), "done")

    def test_ui_thread_delay_uses_milliseconds_and_is_cancellable(self):
        called = threading.Event()
        timer = run_on_ui_thread(called.set, delay=20)
        self.assertIsInstance(timer, threading.Timer)
        self.assertTrue(called.wait(1))

        never_called = threading.Event()
        cancelled = run_on_ui_thread(never_called.set, delay=10_000)
        cancelled.cancel()
        self.assertFalse(never_called.wait(0.05))

    def test_ui_thread_rejects_bad_callback_and_delay(self):
        with self.assertRaises(TypeError):
            run_on_ui_thread(None)
        with self.assertRaises(TypeError):
            run_on_ui_thread(lambda: None, delay=True)
        with self.assertRaises(ValueError):
            run_on_ui_thread(lambda: None, delay=float("inf"))

    def test_clipboard_helper_validates_text_and_requires_host_dispatch(self):
        with self.assertRaises(TypeError):
            copy_to_clipboard(123)
        with self.assertRaisesRegex(RuntimeError, "outside a host callback"):
            copy_to_clipboard("text")


if __name__ == "__main__":
    unittest.main()
