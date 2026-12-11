"""Desktop intent-handler bridge compatible with exteraGram's public API."""

from __future__ import annotations

from dataclasses import dataclass, field
import inspect
import re
from urllib.parse import parse_qsl, urlsplit

from extera_utils.lifecycle import capture_scope


_PATH_ARG = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)}")


@dataclass
class _Uri:
	value: str

	def _parts(self):
		return urlsplit(self.value)

	def getScheme(self): return self._parts().scheme or None
	def getHost(self): return self._parts().hostname
	def getPath(self): return self._parts().path or None
	def getQuery(self): return self._parts().query or None
	def getEncodedPath(self): return self._parts().path or None
	def getEncodedQuery(self): return self._parts().query or None
	def getFragment(self): return self._parts().fragment or None
	def getLastPathSegment(self):
		return next((part for part in reversed(self._parts().path.split("/")) if part), None)
	def getPathSegments(self):
		return [part for part in self._parts().path.split("/") if part]
	def getQueryParameter(self, name):
		return next((value for key, value in parse_qsl(
			self._parts().query, keep_blank_values=True) if key == name), None)
	def __str__(self): return self.value


@dataclass
class _Intent:
	url: str
	action: str | None = None
	flags: int = 0
	type: str | None = None
	categories: set[str] = field(default_factory=set)

	def getData(self): return _Uri(self.url)
	def getDataString(self): return self.url
	def getAction(self): return self.action
	def getFlags(self): return self.flags
	def getType(self): return self.type
	def getCategories(self): return self.categories


class IntentsManager:
	_AS = ["tg", "https", "http"]

	@dataclass
	class HandlerInfo:
		callback: object
		scheme: str | None = None
		host: str | None = None
		path: str | None = None
		required_path_args_names: list[str] | None = None
		priority: int | None = 0
		action: str | None = None
		whitelist_flags: list[int] | None = None
		blacklist_flags: list[int] | None = None
		type: str | None = None
		categories: list[str] | None = None

	@dataclass
	class _Handler:
		handler_id: str
		callback: object
		hook_type: str
		priority: int
		filter: HandlerInfo

	@dataclass
	class HandlerHandle:
		handler_id: str

		def unhandle(self):
			IntentsManager.unhandle(self.handler_id)

	class HandlerNotRegistered(Exception):
		def __init__(self, handler_id):
			super().__init__(f"Handler '{handler_id}' is not registered.")

	_handlers = {}
	_next_id = 0

	@staticmethod
	def parse(url: str) -> dict[str, str]:
		if not isinstance(url, str):
			raise TypeError("URL must be a string")
		parts = urlsplit(url)
		if not parts.scheme or not parts.netloc:
			raise ValueError(f"Invalid uri: {url}")
		result = {"scheme": parts.scheme, "host": parts.netloc}
		if parts.path:
			result["path"] = parts.path.lstrip("/")
		if parts.query:
			result["query"] = parts.query
		return result

	@classmethod
	def _install(cls, info, hook_type):
		if not isinstance(info, cls.HandlerInfo):
			raise TypeError("handler must be a HandlerInfo")
		if not callable(info.callback):
			raise TypeError("handler callback must be callable")
		from extera_utils.lifecycle import bind
		callback = bind(info.callback)
		cls._next_id += 1
		handler_id = f"desktop-intent-{cls._next_id}"
		cls._handlers[handler_id] = cls._Handler(handler_id, callback, hook_type,
			0 if info.priority is None else int(info.priority), info)
		scope = capture_scope(info.callback)
		if scope is not None:
			scope.register_cleanup(lambda: cls.unhandle(handler_id))
		return cls.HandlerHandle(handler_id)

	@classmethod
	def new_global_before_handler(cls, info):
		return cls._install(info, "before")

	@classmethod
	def new_global_after_handler(cls, info):
		return cls._install(info, "after")

	@classmethod
	def unhandle(cls, handler_id):
		if handler_id not in cls._handlers:
			raise cls.HandlerNotRegistered(handler_id)
		del cls._handlers[handler_id]

	@classmethod
	def has_handlers(cls):
		return bool(cls._handlers)

	@classmethod
	def clear(cls):
		cls._handlers.clear()

	@classmethod
	def _path_arguments(cls, template, path):
		if not template:
			return {}
		pattern = "^" + _PATH_ARG.sub(r"(?P<\1>[^/]+)", re.escape(template).replace(r"\{", "{").replace(r"\}", "}")) + "$"
		try:
			match = re.match(pattern, path or "")
		except re.error:
			return {}
		return match.groupdict() if match else {}

	@classmethod
	def _matches(cls, handler, intent, parts, query):
		info = handler.filter
		scheme = parts.scheme.lower()
		host = (parts.hostname or "").lower()
		path = parts.path or ""
		if info.scheme and info.scheme.strip().lower() != scheme: return None
		if info.host and info.host.strip().lower() != host: return None
		if info.action and info.action.strip() != (intent.action or ""): return None
		if info.type and info.type.strip() != (intent.type or ""): return None
		if info.path:
			template = "/" + info.path.lstrip("/")
			args = cls._path_arguments(template, path)
			if not args and template != path:
				return None
		else:
			args = {}
		required = {str(name).strip() for name in (info.required_path_args_names or ()) if str(name).strip()}
		if not required.issubset(query.keys() | args.keys()): return None
		if info.categories and not set(info.categories).issubset(intent.categories): return None
		whitelist = [int(flag) for flag in (info.whitelist_flags or ())]
		blacklist = [int(flag) for flag in (info.blacklist_flags or ())]
		if whitelist and not any(intent.flags & flag for flag in whitelist): return None
		if any(intent.flags & flag for flag in blacklist): return None
		return args

	@classmethod
	def _invoke(cls, handler, intent, parts, query, path_args):
		callback = handler.callback
		available = {
			**path_args, **query,
			"intent": intent, "scheme": parts.scheme or None,
			"host": parts.hostname, "path": parts.path or None,
			"query_args": query, "action": intent.action,
			"flags": intent.flags, "type": intent.type,
			"categories": intent.categories,
		}
		standard_names = ("intent", "scheme", "host", "path", "query_args",
			"action", "flags", "type", "categories")
		standard_args = [available[name] for name in standard_names]
		signature = inspect.signature(getattr(callback, "_fn", callback))
		args, kwargs = [], {}
		consumed, bound = set(), set()
		varargs = varkw = False
		for parameter in signature.parameters.values():
			if parameter.kind is inspect.Parameter.VAR_POSITIONAL:
				varargs = True
				continue
			if parameter.kind is inspect.Parameter.VAR_KEYWORD:
				varkw = True
				continue
			if parameter.name not in available:
				if parameter.default is inspect.Parameter.empty:
					raise TypeError(f"No intent value for parameter {parameter.name!r}")
				continue
			value = available[parameter.name]
			bound.add(parameter.name)
			if parameter.name in standard_names: consumed.add(parameter.name)
			if parameter.kind in (inspect.Parameter.POSITIONAL_ONLY,
					inspect.Parameter.POSITIONAL_OR_KEYWORD):
				args.append(value)
			else:
				kwargs[parameter.name] = value
		if varargs:
			args.extend(value for name, value in zip(standard_names, standard_args)
				if name not in consumed)
		if varkw:
			kwargs.update((key, value) for key, value in available.items() if key not in bound)
		return callback(*args, **kwargs)

	@classmethod
	def dispatch(cls, url, *, action=None, flags=0, type=None, categories=()):
		if not isinstance(url, str):
			raise TypeError("URL must be a string")
		parts = urlsplit(url)
		query = {}
		for key, value in parse_qsl(parts.query, keep_blank_values=True):
			if key: query[key] = value
		intent = _Intent(url, action, int(flags), type, set(map(str, categories or ())))
		matched = []
		for handler in tuple(cls._handlers.values()):
			args = cls._matches(handler, intent, parts, query)
			if args is not None:
				matched.append((handler, args))
		matched.sort(key=lambda pair: pair[0].priority)
		handled = False
		for hook_type in ("before", "after"):
			for handler, path_args in matched:
				if handler.hook_type != hook_type:
					continue
				try:
					result = cls._invoke(handler, intent, parts, query, path_args)
				except Exception as error:
					import logging
					logging.getLogger("ayugram.plugin.intents").exception(
						"Intent handler failed: %s", error)
					continue
				if hook_type == "before" and result is True:
					handled = True
					break
		return {"handled": handled, "matched": len(matched)}
