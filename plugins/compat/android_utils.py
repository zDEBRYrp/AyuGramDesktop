"""Small desktop implementations of exteraGram's platform-neutral helpers."""

import logging
import math
import uuid
from concurrent.futures import Future
from threading import RLock

_logger = logging.getLogger("ayugram.plugin")
_ui_callbacks = {}
_ui_callbacks_lock = RLock()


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
	"""Queue a callback on AyuGram's Qt UI thread after a millisecond delay."""
	if not callable(callback):
		raise TypeError("UI callback must be callable")
	if isinstance(delay, bool) or not isinstance(delay, (int, float)):
		raise TypeError("UI callback delay must be a number of milliseconds")
	if isinstance(delay, int):
		if delay > 2147483647:
			raise ValueError("UI callback delay must not exceed 2147483647 ms")
		delay = max(0, delay)
	elif not math.isfinite(delay):
		raise ValueError("UI callback delay must be finite")
	elif delay > 2147483647:
		raise ValueError("UI callback delay must not exceed 2147483647 ms")
	from desktop_effects import emit_effect
	from extera_utils.lifecycle import bind_task
	callback_id = uuid.uuid4().hex
	managed = bind_task(callback, once=True)
	with _ui_callbacks_lock:
		_ui_callbacks[callback_id] = managed
	def cancel():
		with _ui_callbacks_lock:
			_ui_callbacks.pop(callback_id, None)
		try:
			emit_effect({"type": "cancel_ui_callback", "callback_id": callback_id})
		except RuntimeError:
			# Plugin teardown can cancel after the host callback has returned.
			pass
	managed.set_cancel(cancel)
	try:
		emit_effect({"type": "schedule_ui_callback", "callback_id": callback_id,
			"delay_ms": max(0, math.ceil(delay))})
	except BaseException:
		managed.cancel()
		raise
	return managed


def run_on_ui_thread_async(callback, *args, **kwargs):
	if not callable(callback):
		raise TypeError("UI callback must be callable")
	future = Future()
	handle = run_on_ui_thread(lambda: _complete_future(
		future, callback, args, kwargs))
	future.add_done_callback(lambda completed: handle.cancel()
		if completed.cancelled() else None)
	return future


def _complete_future(future, callback, args, kwargs):
	if not future.set_running_or_notify_cancel():
		return None
	try:
		future.set_result(callback(*args, **kwargs))
	except BaseException as error:
		future.set_exception(error)
	return None


def dispatch_ui_callback(callback_id):
	with _ui_callbacks_lock:
		callback = _ui_callbacks.pop(callback_id, None)
	return callback() if callback is not None else None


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
		try:
			return self.callback(view)
		except Exception as error:
			log(f"Error in onClick listener: {error}")

	__call__ = onClick


class OnLongClickListener(_Listener):
	"""Python-backed desktop counterpart of View.OnLongClickListener."""
	def onLongClick(self, view):
		if self.callback.cancelled:
			return False
		try:
			result = self.callback(view)
			return True if result is None else bool(result)
		except Exception as error:
			log(f"Error in onLongClick listener: {error}")
			return False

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
