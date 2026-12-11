"""Plugin-scoped callback lifetime helpers compatible with exteraGram."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import inspect
import sys
from threading import Event, RLock
from weakref import WeakSet


_scopes = {}
_lock = RLock()
_current = ContextVar("ayugram_plugin_lifecycle", default=None)
_cleanup_scope = ContextVar("ayugram_plugin_cleanup", default=None)


class PluginScope:
	def __init__(self, plugin_id, plugin=None):
		self.plugin_id = plugin_id
		self.plugin = plugin
		self.stop_event = Event()
		self._callbacks = WeakSet()
		self._cleanups = set()
		self._lock = RLock()

	def register_cleanup(self, cleanup):
		if not callable(cleanup):
			raise TypeError("cleanup must be callable")
		callback = ManagedCallback(None, self, allow_stopped=True)
		with self._lock:
			stopped = self.stop_event.is_set()
			if not stopped:
				self._cleanups.add(callback)
				self._callbacks.add(callback)
		def run_cleanup():
			with cleanup_context(self):
				cleanup()
		callback.set_cancel(run_cleanup)
		if stopped:
			callback.cancel()
		return callback

	def close(self):
		with self._lock:
			self.stop_event.set()
			callbacks = tuple(self._callbacks)
			self._callbacks.clear()
			self._cleanups.clear()
		for callback in callbacks:
			callback.cancel()


class ManagedCallback:
	def __init__(self, fn, scope=None, once=False, *, allow_stopped=False):
		if fn is not None and not callable(fn):
			raise TypeError("Managed callback must be callable")
		self.scope = scope
		self._fn = fn
		self._once = bool(once or allow_stopped)
		self._allow_stopped = allow_stopped
		self._cancel = None
		self._finished = False
		self._cancelled = False
		self._lock = RLock()
		if scope is not None and not allow_stopped:
			with scope._lock:
				if scope.stop_event.is_set():
					self._fn = None
					self._cancelled = True
				else:
					scope._callbacks.add(self)

	@property
	def cancelled(self):
		with self._lock:
			return self._cancelled or (
				not self._allow_stopped and self.scope is not None
				and self.scope.stop_event.is_set())

	def set_cancel(self, cancel):
		if not callable(cancel):
			raise TypeError("cancel must be callable")
		with self._lock:
			if self._cancelled:
				run_now = True
			elif not self._finished:
				self._cancel = cancel
				run_now = False
			else:
				run_now = False
		if run_now:
			self._run_cancel(cancel)

	def _detach(self):
		if self.scope is not None:
			with self.scope._lock:
				self.scope._callbacks.discard(self)
				self.scope._cleanups.discard(self)

	def _run_cancel(self, callback):
		try:
			with cleanup_context(self.scope):
				callback()
		except Exception:
			import traceback
			traceback.print_exc(file=sys.stderr)

	def cancel(self):
		with self._lock:
			if self._cancelled:
				return False
			self._cancelled = True
			self._fn = None
			callback, self._cancel = self._cancel, None
		self._detach()
		if callback is not None:
			self._run_cancel(callback)
		return True

	def __call__(self, *args, **kwargs):
		with self._lock:
			if (self._cancelled or self._finished
					or (not self._allow_stopped and self.scope is not None
						and self.scope.stop_event.is_set())):
				return None
			fn = self._fn
			if self._once:
				self._finished = True
				self._fn = None
				self._cancel = None
		if self._once:
			self._detach()
		if fn is None:
			return None
		token = _current.set(self.scope)
		try:
			if self.scope is not None and self.scope.plugin is not None:
				from runtime import _plugin_scope
				with _plugin_scope(self.scope.plugin):
					return fn(*args, **kwargs)
			return fn(*args, **kwargs)
		finally:
			_current.reset(token)


def begin(plugin_id, plugin=None):
	stop(plugin_id)
	with _lock:
		_scopes[plugin_id] = PluginScope(plugin_id, plugin)
	return _scopes[plugin_id]


def stop(plugin_id):
	with _lock:
		scope = _scopes.get(plugin_id)
	if scope is not None:
		scope.close()
	return scope


def stop_all():
	with _lock:
		scopes = tuple(_scopes.values())
	for scope in scopes:
		scope.close()


def capture_scope(fn=None):
	scope = _current.get()
	if scope is not None:
		return scope
	try:
		from plugin_settings import _plugin
		plugin = _plugin()
	except RuntimeError:
		plugin = None
	if plugin is not None:
		with _lock:
			return _scopes.get(plugin.id)
	module_name = getattr(fn, "__module__", "")
	module = sys.modules.get(module_name)
	if module is not None:
		plugin_scope = vars(module).get("__extera_plugin_scope__")
		if isinstance(plugin_scope, PluginScope):
			return plugin_scope
	return None


def bind(fn, *, once=False):
	return ManagedCallback(fn, capture_scope(fn), once)


@contextmanager
def plugin_context(plugin_id):
	with _lock:
		scope = _scopes.get(plugin_id)
	if scope is None:
		yield
		return
	token = _current.set(scope)
	try:
		yield
	finally:
		_current.reset(token)


@contextmanager
def cleanup_context(scope):
	token = _current.set(scope)
	cleanup_token = _cleanup_scope.set(scope)
	try:
		yield
	finally:
		_cleanup_scope.reset(cleanup_token)
		_current.reset(token)


def bind_task(fn, *, once=False, scope=None):
	return ManagedCallback(fn, scope or capture_scope(fn), once)


def bind_request(fn):
	return ManagedCallback(fn, capture_scope(fn), once=True)
