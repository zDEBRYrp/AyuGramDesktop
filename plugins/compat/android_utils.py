"""Small desktop implementations of exteraGram's platform-neutral helpers."""

import logging
from concurrent.futures import Future

_logger = logging.getLogger("ayugram.plugin")


def log(*values):
	_logger.info(" ".join(map(str, values)))


def run_on_ui_thread(callback, *args, **kwargs):
	"""Run a callback synchronously in the worker (there is no Android UI thread)."""
	return callback(*args, **kwargs)


def run_on_ui_thread_async(callback, *args, **kwargs):
	future = Future()
	try:
		future.set_result(callback(*args, **kwargs))
	except BaseException as error:
		future.set_exception(error)
	return future


class R:
	"""Runnable adapter for SDK plugins using ``R(lambda: ...)``."""
	def __init__(self, callback):
		self.callback = callback

	def run(self):
		return self.callback()


def __getattr__(name):
	if name.startswith("__"):
		raise AttributeError(name)
	if name in {"run_on_ui_thread", "run_on_ui_thread_async", "log", "R"}:
		return globals()[name]
	raise NotImplementedError(
		f"android_utils.{name} requires Android and is unavailable in AyuGram Desktop"
	)
