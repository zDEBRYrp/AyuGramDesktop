"""Python-backed subset of exteraGram's managed class-proxy DSL.

Desktop proxies can wrap classes exposed by the Python compatibility layer.
They retain the SDK's peer/decorator API but do not manufacture JVM classes.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import wraps
from threading import RLock
from weakref import WeakValueDictionary


@dataclass(frozen=True)
class _MethodSpec:
	kind: str
	java_name: str | None = None
	return_type: object = None
	arg_types: tuple = ()
	modifiers: str = "public"
	throws: tuple = ()
	code: str | None = None
	arguments: tuple = ()


def _decorator(kind, *signature, arg_types=None, return_type=None,
		modifiers="public", throws=None, name=None, code=None, arguments=None,
		override=False):
	if arg_types is None:
		if signature:
			arg_types = signature[-1] if isinstance(signature[-1], (list, tuple)) else ()
		else:
			arg_types = ()
	if isinstance(arg_types, str):
		arg_types = (arg_types,)
	if not isinstance(arg_types, (tuple, list)):
		raise TypeError("arg_types must be a sequence")
	if throws is None:
		throws = ()
	elif isinstance(throws, str):
		throws = (throws,)
	if arguments is None:
		arguments = ()
	spec = _MethodSpec(kind, name, return_type, tuple(arg_types), modifiers,
		tuple(throws), code, tuple(arguments))
	def decorate(fn):
		current = list(getattr(fn, "__extera_class_methods__", ()))
		current.append(spec)
		fn.__extera_class_methods__ = tuple(current)
		return fn
	return decorate


def joverride(*signature, arg_types=None, modifiers="public", throws=None, name=None):
	if signature and isinstance(signature[0], str):
		name = signature[0] if name is None else name
		if len(signature) > 1:
			arg_types = signature[1] if arg_types is None else arg_types
	return _decorator("override", *signature, arg_types=arg_types,
		modifiers=modifiers, throws=throws, name=name)


def joverload(name, arg_types, *, modifiers="public", throws=None):
	if not isinstance(name, str) or not name:
		raise ValueError("Java method name must be a non-empty string")
	return _decorator("override", arg_types=arg_types, modifiers=modifiers,
		throws=throws, name=name)


def jmethod(*signature, return_type=None, arg_types=None, modifiers="public",
		throws=None, name=None):
	if signature:
		if len(signature) >= 3:
			name, return_type, arg_types = signature[:3]
		elif len(signature) == 2:
			return_type, arg_types = signature
		elif len(signature) == 1:
			return_type = signature[0]
	return _decorator("method", arg_types=arg_types, return_type=return_type,
		modifiers=modifiers, throws=throws, name=name)


def jMVELmethod(*signature, return_type=None, arguments=None, arg_types=None,
		modifiers="public", throws=None, name=None, code="", override=False):
	if signature:
		if len(signature) >= 2:
			name, code = signature[:2]
		elif len(signature) == 1:
			code = signature[0]
	if isinstance(throws, str):
		throws = (throws,)
	if isinstance(arguments, dict):
		arguments = tuple(arguments.items())
	return _MVELDeclaration(_MethodSpec(
		"mvel_override" if override else "mvel_method", name, return_type,
		tuple(arg_types or ()), modifiers, tuple(throws or ()), code,
		tuple(arguments or ())))


def jMVELoverride(*signature, code="", arguments=None, arg_types=None,
		modifiers="public", throws=None, name=None):
	return jMVELmethod(*signature, code=code, arguments=arguments,
		arg_types=arg_types, modifiers=modifiers, throws=throws,
		name=name, override=True)


jmvelmethod = jMVELmethod
jmveloverride = jMVELoverride


class _Field:
	def __init__(self, field_type, default=None, *, has_default=False,
			modifiers="public", methods=None):
		self.field_type = field_type
		self.default = default
		self.has_default = has_default
		self.modifiers = modifiers
		self.methods = tuple(methods or ())
		self.name = None
		self.storage_name = None

	def __set_name__(self, owner, name):
		self.name = name
		self.storage_name = "_extera_field_" + name

	def __get__(self, instance, owner=None):
		if instance is None:
			return self
		if self.storage_name in instance.__dict__:
			return instance.__dict__[self.storage_name]
		return _copy_value(self.default) if self.has_default else None

	def __set__(self, instance, value):
		instance.__dict__[self.storage_name] = value

	def install_accessors(self, owner):
		for kind, method_name, _modifiers in self.methods:
			selected = method_name or (("get" if kind == "get" else "set")
				+ self.name[:1].upper() + self.name[1:])
			if not isinstance(selected, str) or not selected:
				raise ValueError("Field accessor name must be a non-empty string")
			if kind == "get":
				def getter(instance, __field=self):
					return __field.__get__(instance, type(instance))
				method = getter
			elif kind == "set":
				def setter(instance, value, __field=self):
					__field.__set__(instance, value)
					return None
				method = setter
			else:
				raise ValueError(f"Unknown field accessor kind: {kind!r}")
			if not hasattr(owner, selected):
				method.__name__ = selected
				setattr(owner, selected, method)


class _MVELDeclaration:
	"""Preserve MVEL declarations for inspection; the desktop has no MVEL VM."""
	def __init__(self, spec):
		self.__extera_class_methods__ = (spec,)
		self.name = None

	def __set_name__(self, owner, name):
		self.name = name

	def __get__(self, instance, owner=None):
		if instance is None:
			return self
		raise NotImplementedError("MVEL-backed Java methods require the Android DexMaker runtime")


def _copy_value(value):
	if isinstance(value, (list, dict, set)):
		return value.copy()
	return value


def jfield(field_type, *, default=... , modifiers="public", methods=None):
	return _Field(field_type, None if default is ... else default,
		has_default=default is not ..., modifiers=modifiers, methods=methods)


def jgetmethod(name=None, *, modifiers="public"):
	return ("get", name, modifiers)


def jsetmethod(name=None, *, modifiers="public"):
	return ("set", name, modifiers)


def jconstructor(*signature, arg_types=None):
	if arg_types is None and signature:
		arg_types = signature[-1] if isinstance(signature[-1], (list, tuple)) else ()
	return _decorator("constructor", arg_types=arg_types)


def jpreconstructor(*signature, arg_types=None):
	if arg_types is None and signature:
		arg_types = signature[-1] if isinstance(signature[-1], (list, tuple)) else ()
	return _decorator("preconstructor", arg_types=arg_types)


def jclassbuilder():
	def decorate(fn):
		fn.__extera_class_builder__ = True
		return fn
	return decorate


class _PeerRegistry:
	def __init__(self):
		self._lock = RLock()
		self._peers = WeakValueDictionary()

	def attach(self, java_object, peer):
		try:
			with self._lock:
				self._peers[id(java_object)] = peer
		except TypeError:
			pass

	def find(self, java_object):
		with self._lock:
			return self._peers.get(id(java_object))


_peers = _PeerRegistry()


class Base:
	"""Managed Python peer for a Python-backed desktop shim class."""

	def __init__(self, *args, **kwargs):
		if "_extera_java_instance" not in self.__dict__:
			self._initialize_java_instance(args, kwargs)

	def _initialize_java_instance(self, args=(), kwargs=None):
		java_class = type(self).__dict__.get("__extera_java_class__")
		if java_class is None:
			self.__dict__["_extera_java_instance"] = self
			return self
		if not isinstance(java_class, type):
			raise TypeError("Desktop class proxies require a Python-backed base class")
		instance = java_class(*args, **(kwargs or {}))
		self.__dict__["_extera_java_instance"] = instance
		_peers.attach(instance, self)
		return instance

	@property
	def java(self):
		return self.__dict__.get("_extera_java_instance", self)

	@property
	def this(self):
		return self

	@classmethod
	def bind(cls, java_class, *interfaces, methods=None, constructors=None,
		custom_name=None):
		if not isinstance(java_class, type):
			raise TypeError("Desktop class proxies require a Python-backed base class")
		cls.__extera_java_class__ = java_class
		cls.__extera_interfaces__ = tuple(interfaces)
		cls.__extera_methods__ = methods
		cls.__extera_constructors__ = constructors
		cls.__extera_custom_name__ = custom_name
		for value in tuple(vars(cls).values()):
			if isinstance(value, _Field):
				value.install_accessors(cls)
		_install_parent_bridges(cls)
		return cls

	@classmethod
	def extends(cls, java_class, *interfaces, **options):
		return cls.bind(java_class, *interfaces, **options)

	@classmethod
	def java_class(cls):
		return cls.__dict__.get("__extera_java_class__")

	@classmethod
	def new_instance(cls, *args, init_args=None):
		peer = cls.__new__(cls)
		peer._initialize_java_instance(args)
		initializer = cls.__init__
		peer_args = args if init_args is None else tuple(init_args)
		if initializer is not Base.__init__:
			initializer(peer, *peer_args)
		else:
			Base.__init__(peer, *peer_args)
		return peer

	@classmethod
	def new_java_instance(cls, *args):
		return cls.new_instance(*args).java

	@classmethod
	def from_java(cls, instance, *, init_args=None):
		peer = _peers.find(instance)
		if peer is not None:
			return peer
		peer = cls.__new__(cls)
		peer.__dict__["_extera_java_instance"] = instance
		_peers.attach(instance, peer)
		if init_args is not None:
			initializer = cls.__init__
			if initializer is not Base.__init__:
				initializer(peer, *init_args)
		return peer

	def jrelease(self):
		instance = self.__dict__.pop("_extera_java_instance", None)
		self.on_release()
		return instance is not None

	def on_release(self):
		pass

	@classmethod
	def _resolved_jmethods(cls):
		return _collect_specs(cls, {"override", "method", "mvel_method", "mvel_override"})

	@classmethod
	def _resolved_jconstructors(cls):
		return _collect_specs(cls, {"constructor", "preconstructor"})

	def __getattr__(self, name):
		instance = self.__dict__.get("_extera_java_instance")
		if instance is None or instance is self:
			raise AttributeError(name)
		for python_name, spec in _collect_specs(type(self), {"override"}):
			java_name = spec.java_name or python_name
			if name == java_name:
				return object.__getattribute__(self, python_name)
			if name == python_name:
				return getattr(instance, java_name)
		return getattr(instance, name)


def _collect_specs(cls, kinds):
	result = []
	for name, value in vars(cls).items():
		for spec in getattr(value, "__extera_class_methods__", ()):
			if spec.kind in kinds:
				result.append((name, spec))
	return tuple(result)


def _install_parent_bridges(cls):
	for python_name, spec in _collect_specs(cls, {"override"}):
		if python_name in Base.__dict__:
			continue
		current = getattr(Base, python_name, None)
		if getattr(current, "__extera_parent_bridge__", False):
			continue
		def bridge(self, *args, __python_name=python_name, **kwargs):
			method_spec = next((candidate for name, candidate in
				_collect_specs(type(self), {"override"}) if name == __python_name), None)
			if method_spec is None:
				raise AttributeError(__python_name)
			return getattr(self.java, method_spec.java_name or __python_name)(*args, **kwargs)
		bridge.__name__ = python_name
		bridge.__extera_parent_bridge__ = True
		setattr(Base, python_name, bridge)


def java_subclass(java_class, *interfaces, methods=None, constructors=None,
		custom_name=None):
	def decorate(cls):
		if not issubclass(cls, Base):
			raise TypeError("java_subclass classes must extend extera_utils.classes.Base")
		return cls.bind(java_class, *interfaces, methods=methods,
			constructors=constructors, custom_name=custom_name)
	return decorate


class _JavaHelper:
	Override = staticmethod(joverride)
	Overload = staticmethod(joverload)
	Method = staticmethod(jmethod)
	MVELMethod = staticmethod(jMVELmethod)
	MVELOverride = staticmethod(jMVELoverride)
	Constructor = staticmethod(jconstructor)
	PreConstructor = staticmethod(jpreconstructor)
	Field = staticmethod(jfield)
	GetMethod = staticmethod(jgetmethod)
	SetMethod = staticmethod(jsetmethod)
	ClassBuilder = staticmethod(jclassbuilder)


JHelper = _JavaHelper()
PyObj = Base
