import sys
import tempfile
import unittest
from pathlib import Path
from extera_utils import lifecycle
from runtime import PluginRuntime


class LifecycleTests(unittest.TestCase):
	def tearDown(self):
		lifecycle.stop_all()

	def test_bound_callback_stops_with_plugin(self):
		class Plugin:
			id = "lifecycle_test"

		plugin = Plugin()
		lifecycle.begin(plugin.id, plugin)
		calls = []
		with lifecycle.plugin_context(plugin.id):
			callback = lifecycle.bind(lambda: calls.append("called"))
		lifecycle.stop(plugin.id)
		self.assertIsNone(callback())
		self.assertEqual(calls, [])

	def test_cleanup_runs_once_after_scope_stops(self):
		class Plugin:
			id = "cleanup_test"

		plugin = Plugin()
		lifecycle.begin(plugin.id, plugin)
		calls = []
		with lifecycle.plugin_context(plugin.id):
			cleanup = lifecycle.capture_scope().register_cleanup(
				lambda: calls.append("cleanup"))
		lifecycle.stop(plugin.id)
		cleanup.cancel()
		self.assertEqual(calls, ["cleanup"])

	def test_queue_callback_cancelled_on_unload(self):
		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / "queued.plugin"
			path.write_text('''from base_plugin import BasePlugin
from client_utils import run_on_queue
from threading import Event
__id__ = "queued"
__name__ = "queued"
from threading import Event
ran = Event()
class Queued(BasePlugin):
    def on_plugin_load(self):
        global future
        future = run_on_queue(lambda: ran.set(), delay=60000)
''', encoding="utf-8")
			runtime = PluginRuntime()
			module_names_before = set(sys.modules)
			runtime.load(path)
			module = sys.modules[runtime._plugins["queued"][1]]
			runtime.unload("queued")
			self.assertFalse(module.ran.wait(0.05))
			self.assertTrue(module.future.cancelled())
			runtime.close()
			for name in set(sys.modules) - module_names_before:
				if name.startswith("queued"):
					sys.modules.pop(name, None)


if __name__ == "__main__":
	unittest.main()
