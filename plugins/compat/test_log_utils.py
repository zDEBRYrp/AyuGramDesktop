import io
import unittest
from contextlib import redirect_stderr

from log_utils import LogLevel, Logger, dump


class LogUtilsTests(unittest.TestCase):
	def test_levels_formatting_handlers_and_child_propagation(self):
		root = Logger("plugin.test_logger")
		root.level = LogLevel.INFO
		child = root.child("network")
		records = []
		root.add_handler(records.append)
		child.debug("not emitted")
		child.info("chat %s", 42)
		self.assertEqual(len(records), 1)
		self.assertEqual(records[0].tag, "plugin.test_logger.network")
		self.assertEqual(records[0].message, "chat 42")
		self.assertIn("chat 42", records[0].text)
		self.assertFalse(root.remove_handler(lambda _record: None))
		self.assertTrue(root.remove_handler(records.append))
		self.assertTrue(records.append not in root._handlers)

	def test_handler_errors_do_not_reenter_handlers(self):
		logger = Logger("plugin.test_handler_error")
		seen = []
		def broken(record):
			seen.append(record.message)
			logger.info("from handler")
			raise RuntimeError("handler error")
		logger.add_handler(broken)
		with redirect_stderr(io.StringIO()):
			logger.warning("outer")
		self.assertEqual(seen, ["outer"])

	def test_dump_walks_fields_without_evaluating_properties(self):
		class Sample:
			def __init__(self):
				self.value = 7
				self.reads = 0
			@property
			def dangerous(self):
				self.reads += 1
				raise AssertionError("must not run")
		sample = Sample()
		text = dump(sample)
		self.assertIn("value = 7", text)
		self.assertNotIn("dangerous", text)
		self.assertEqual(sample.reads, 0)

	def test_logger_dump_and_timed_scope(self):
		logger = Logger("plugin.test_timing")
		records = []
		logger.add_handler(records.append)
		logger.dump({"key": [1, 2]}, "payload")
		with logger.timed("work"):
			pass
		self.assertIn("payload", records[0].message)
		self.assertIn("work took", records[1].message)
		with self.assertRaisesRegex(ValueError, "failure"):
			with logger.timed("failed work"):
				raise ValueError("failure")
		self.assertIn("(failed)", records[-1].message)

	def test_log_level_values_and_validation(self):
		logger = Logger("plugin.test_levels")
		logger.level = "verbose"
		self.assertEqual(logger.effective_level, LogLevel.VERBOSE)
		logger.level = "2"
		self.assertEqual(logger.effective_level, 2)
		with self.assertRaises(ValueError):
			logger.level = "not-a-level"


if __name__ == "__main__":
	unittest.main()
