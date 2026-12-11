"""Small desktop implementations of exteraGram's platform-neutral helpers."""

import logging
import math
from concurrent.futures import Future
from threading import Timer

_logger = logging.getLogger("ayugram.plugin")


def log(*values):
	_logger.info(" ".join(map(str, values)))


def copy_to_clipboard(text):
	if not isinstance(text, str):
		raise TypeError("Clipboard text must be a string")
	from desktop_effects import emit_effect
	emit_effect({"type": "clipboard", "text": text})
	emit_effect({"type": "bulletin", "text": "Text copied to clipboard",
		"kind": "success", "duration": 2500})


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
	from extera_utils.lifecycle import bind_task
	callback = bind_task(callback)
	if delay <= 0:
		return callback()
	timer = Timer(delay / 1000, callback)
	timer.daemon = True
	timer.start()
	callback.set_cancel(timer.cancel)
	return timer


def run_on_ui_thread_async(callback, *args, **kwargs):
	future = Future()
	try:
		future.set_result(callback(*args, **kwargs))
	except BaseException as error:
		future.set_exception(error)
	return future


class _Listener:
	def __init__(self, callback):
		if not callable(callback):
			raise TypeError("Listener callback must be callable")
		from extera_utils.lifecycle import bind_task
		self.callback = bind_task(callback)

	def jrelease(self):
		return self.callback.cancel()


class R(_Listener):
	"""Runnable adapter for SDK plugins using ``R(lambda: ...)``."""
	def __init__(self, callback):
		super().__init__(callback)

	def run(self):
		return self.callback()

	__call__ = run


class OnClickListener(_Listener):
	"""Python-backed desktop counterpart of View.OnClickListener."""
	def onClick(self, view):
		return self.callback(view)

	__call__ = onClick


class OnLongClickListener(_Listener):
	"""Python-backed desktop counterpart of View.OnLongClickListener."""
	def onLongClick(self, view):
		if self.callback.cancelled:
			return False
		result = self.callback(view)
		if not isinstance(result, bool):
			raise TypeError("OnLongClickListener callback must return bool")
		return result

	__call__ = onLongClick


def __getattr__(name):
	if name.startswith("__"):
		raise AttributeError(name)
	if name in {"run_on_ui_thread", "run_on_ui_thread_async", "log", "copy_to_clipboard",
			"R", "OnClickListener", "OnLongClickListener"}:
		return globals()[name]
	raise NotImplementedError(
		f"android_utils.{name} requires Android and is unavailable in AyuGram Desktop"
	)
