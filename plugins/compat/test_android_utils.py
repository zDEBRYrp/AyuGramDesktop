import threading
import unittest

from android_utils import (
    OnClickListener, OnLongClickListener, R, copy_to_clipboard, run_on_ui_thread,
)
from desktop_effects import collect_effects
from extera_utils import lifecycle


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

    def test_listener_adapters_dispatch_expected_arguments_and_results(self):
        clicks = []
        click = OnClickListener(clicks.append)
        click.onClick("view")
        self.assertEqual(clicks, ["view"])

        self.assertTrue(OnLongClickListener(lambda _view: True).onLongClick("view"))
        self.assertFalse(OnLongClickListener(lambda _view: False).onLongClick("view"))
        with self.assertRaises(TypeError):
            OnLongClickListener(lambda _view: None).onLongClick("view")
        with self.assertRaises(TypeError):
            OnClickListener(None)
        with self.assertRaises(TypeError):
            OnLongClickListener(lambda _view: 1).onLongClick("view")

    def test_runnable_and_listeners_stop_with_plugin_scope(self):
        plugin_id = "listener_lifecycle_test"
        lifecycle.begin(plugin_id)
        seen = []
        with lifecycle.plugin_context(plugin_id):
            runnable = R(lambda: seen.append("run"))
            click = OnClickListener(lambda view: seen.append(view))
            long_click = OnLongClickListener(lambda _view: True)
        runnable.run()
        click.onClick("first")
        self.assertTrue(long_click.onLongClick("view"))
        lifecycle.stop(plugin_id)
        runnable.run()
        click.onClick("after-unload")
        self.assertFalse(long_click.onLongClick("view"))
        self.assertEqual(seen, ["run", "first"])

    def test_clipboard_helper_emits_copy_and_success_bulletin(self):
        with self.assertRaises(TypeError):
            copy_to_clipboard(123)
        with collect_effects() as effects:
            copy_to_clipboard("text")
        self.assertEqual(effects, [
            {"type": "clipboard", "text": "text"},
            {"type": "bulletin", "text": "Text copied to clipboard",
                "kind": "success", "duration": 2500},
        ])
        with self.assertRaisesRegex(RuntimeError, "outside a host callback"):
            copy_to_clipboard("text")


if __name__ == "__main__":
    unittest.main()
