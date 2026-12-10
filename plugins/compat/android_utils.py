"""Small desktop implementations of exteraGram's platform-neutral helpers."""

import logging
import math
from concurrent.futures import Future
from threading import Timer

_logger = logging.getLogger("ayugram.plugin")


def log(*values):
	_logger.info(" ".join(map(str, values)))


def run_on_ui_thread(callback, delay=0):
	"""Run now or schedule after an SDK-compatible delay in milliseconds.

	A desktop plugin worker has no Android UI thread, so zero-delay callbacks
	run synchronously. Positive delays use a cancellable daemon timer.
	"""
	if not callable(callback):
		raise TypeError("UI callback must be callable")
	if isinstance(delay, bool) or not isinstance(delay, (int, float)):
		raise TypeError("UI callback delay must be a number of milliseconds")
	if not math.isfinite(delay):
		raise ValueError("UI callback delay must be finite")
	if delay <= 0:
		return callback()
	timer = Timer(delay / 1000, callback)
	timer.daemon = True
	timer.start()
	return timer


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
