"""Python-backed subset of exteraGram's managed class-proxy DSL.

Desktop proxies can wrap classes exposed by the Python compatibility layer.
They retain the SDK's peer/decorator API but do not manufacture JVM classes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import ast
import inspect
import operator
import re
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
		selected_spec = spec
		try:
			parameters = tuple(inspect.signature(fn).parameters.values())[1:]
			inferred_args = tuple(_java_type(item.annotation) for item in parameters)
			if not selected_spec.arg_types and inferred_args and all(inferred_args):
				selected_spec = replace(selected_spec, arg_types=inferred_args)
			if selected_spec.return_type is None and kind in {"method", "override"}:
				inferred_return = _java_type(inspect.signature(fn).return_annotation,
					return_type=True)
				if inferred_return:
					selected_spec = replace(selected_spec, return_type=inferred_return)
		except (TypeError, ValueError):
			pass
		current = list(getattr(fn, "__extera_class_methods__", ()))
		current.append(selected_spec)
		fn.__extera_class_methods__ = tuple(current)
		return fn
	return decorate


def _java_type(annotation, *, return_type=False):
	if annotation is inspect.Signature.empty:
		return None
	if annotation is None and return_type:
		return "void"
	if annotation in (bool, "bool"):
		return "boolean"
	if annotation in (int, "int"):
		return "int"
	if annotation in (float, "float"):
		return "double"
	if annotation in (str, "str", "string"):
		return "java.lang.String"
	if annotation is object:
		return "java.lang.Object"
	return annotation if isinstance(annotation, str) else None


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
	"""Desktop declaration for an MVEL-backed method on a Python proxy."""
	def __init__(self, spec):
		self.__extera_class_methods__ = (spec,)
		self.name = None

	def __set_name__(self, owner, name):
		self.name = name

	def __get__(self, instance, owner=None):
		if instance is None:
			return self
		def invoke(*args):
			return _execute_mvel(instance, self.__extera_class_methods__[0], args)
		return invoke


class _MVELExpression(ast.NodeVisitor):
	"""Evaluate the expression subset used by simple SDK MVEL proxy methods."""

	_BINOPS = {
		ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
		ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
		ast.Mod: operator.mod, ast.BitAnd: operator.and_, ast.BitOr: operator.or_,
	}
	_CMPOPS = {
		ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
		ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
		ast.Is: operator.is_, ast.IsNot: operator.is_not,
	}

	def __init__(self, context):
		self.context = context

	def visit_Expression(self, node):
		return self.visit(node.body)

	def visit_Constant(self, node):
		return node.value

	def visit_Name(self, node):
		if node.id in self.context:
			return self.context[node.id]
		root = self.context.get("__root__")
		if root is not None and hasattr(root, node.id):
			return getattr(root, node.id)
		raise NameError(f"Unknown MVEL name {node.id!r}")

	def visit_Attribute(self, node):
		if node.attr.startswith("_"):
			raise AttributeError("Private attributes are unavailable in desktop MVEL")
		return getattr(self.visit(node.value), node.attr)

	def visit_Call(self, node):
		function = self.visit(node.func)
		if not callable(function):
			raise TypeError("MVEL expression target is not callable")
		return function(*(self.visit(item) for item in node.args),
			**{item.arg: self.visit(item.value) for item in node.keywords})

	def visit_BinOp(self, node):
		left, right = self.visit(node.left), self.visit(node.right)
		if isinstance(node.op, ast.Add) and (isinstance(left, str) or isinstance(right, str)):
			return str(left) + str(right)
		operation = self._BINOPS.get(type(node.op))
		if operation is None:
			raise ValueError(f"Unsupported MVEL binary operator {type(node.op).__name__}")
		return operation(left, right)

	def visit_UnaryOp(self, node):
		value = self.visit(node.operand)
		if isinstance(node.op, ast.Not): return not value
		if isinstance(node.op, ast.USub): return -value
		if isinstance(node.op, ast.UAdd): return +value
		raise ValueError(f"Unsupported MVEL unary operator {type(node.op).__name__}")

	def visit_BoolOp(self, node):
		if isinstance(node.op, ast.And):
			value = self.visit(node.values[0])
			for item in node.values[1:]:
				if not value: return value
				value = self.visit(item)
			return value
		if isinstance(node.op, ast.Or):
			value = self.visit(node.values[0])
			for item in node.values[1:]:
				if value: return value
				value = self.visit(item)
			return value
		raise ValueError("Unsupported MVEL boolean operator")

	def visit_Compare(self, node):
		left = self.visit(node.left)
		for operation_node, comparator in zip(node.ops, node.comparators):
			right = self.visit(comparator)
			operation = self._CMPOPS.get(type(operation_node))
			if operation is None:
				if isinstance(operation_node, ast.In): operation = lambda a, b: a in b
				elif isinstance(operation_node, ast.NotIn): operation = lambda a, b: a not in b
				else: raise ValueError("Unsupported MVEL comparison")
			if not operation(left, right): return False
			left = right
		return True

	def visit_IfExp(self, node):
		return self.visit(node.body if self.visit(node.test) else node.orelse)

	def visit_List(self, node):
		return [self.visit(item) for item in node.elts]

	def visit_Tuple(self, node):
		return tuple(self.visit(item) for item in node.elts)

	def visit_Dict(self, node):
		return {self.visit(key): self.visit(value)
			for key, value in zip(node.keys, node.values)}

	def visit_Subscript(self, node):
		return self.visit(node.value)[self.visit(node.slice)]

	def generic_visit(self, node):
		raise ValueError(f"Unsupported MVEL expression {type(node).__name__}")


def _mvel_expression(source, context):
	source = re.sub(r"\btrue\b", "True", source, flags=re.IGNORECASE)
	source = re.sub(r"\bfalse\b", "False", source, flags=re.IGNORECASE)
	source = re.sub(r"\bnull\b", "None", source, flags=re.IGNORECASE)
	source = source.replace("&&", " and ").replace("||", " or ")
	source = re.sub(r"!(?!=)", " not ", source).strip()
	return _MVELExpression(context).visit(ast.parse(source, mode="eval"))


def _mvel_statements(source):
	statements, current = [], []
	depth = 0
	quote = None
	escaped = False
	for char in source:
		if quote:
			current.append(char)
			if escaped:
				escaped = False
			elif char == "\\":
				escaped = True
			elif char == quote:
				quote = None
			continue
		if char in ("'", '"'):
			quote = char
			current.append(char)
		elif char in "([":
			depth += 1
			current.append(char)
		elif char in ")]":
			depth -= 1
			current.append(char)
		elif char == ";" and depth == 0:
			if "".join(current).strip():
				statements.append("".join(current).strip())
			current = []
		elif char in "\r\n" and depth == 0:
			if "".join(current).strip():
				statements.append("".join(current).strip())
			current = []
		else:
			current.append(char)
	if "".join(current).strip():
		statements.append("".join(current).strip())
	return statements


def _execute_mvel(peer, spec, args):
	java_instance = peer.java
	context = {"self": peer, "python": peer, "py": peer,
		"java": java_instance, "args": list(args), "argc": len(args),
		"__root__": java_instance}
	context.update({f"arg{index}": value for index, value in enumerate(args)})
	for index, (name, _type) in enumerate(spec.arguments):
		if index < len(args):
			context[name] = args[index]
	if spec.kind == "mvel_override":
		proxy_class = type(peer).__dict__.get("__extera_proxy_class__")
		parent = (super(proxy_class, java_instance)
			if proxy_class is not None and isinstance(java_instance, proxy_class)
			else None)
		if parent is not None:
			for name, parent_spec in _collect_specs(type(peer),
					{"override", "mvel_override"}):
				java_name = parent_spec.java_name or name
				if hasattr(parent, java_name):
					context["SUPER_" + java_name] = getattr(parent, java_name)
		for name, _ in spec.arguments:
			context.setdefault(name, None)
	for statement in _mvel_statements(spec.code or ""):
		if statement.startswith("return "):
			return _mvel_expression(statement[7:], context)
		assignment = re.match(r"^([A-Za-z_$][\w$]*)\s*=(?!=)\s*(.+)$", statement, re.S)
		if assignment:
			name = assignment.group(1)
			value = _mvel_expression(assignment.group(2), context)
			if name in context:
				context[name] = value
			elif hasattr(java_instance, name):
				setattr(java_instance, name, value)
			else:
				context[name] = value
		else:
			_mvel_expression(statement, context)
	return None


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

	def detach(self, java_object):
		with self._lock:
			return self._peers.pop(id(java_object), None) is not None


_peers = _PeerRegistry()


def get_peer(java_instance):
	"""Return the Python peer attached to a desktop Java-class proxy."""
	return _peers.find(java_instance)


def _retain_peer(java_instance, peer):
	try:
		java_instance._extera_peer_owner = peer
	except (AttributeError, TypeError):
		pass


class Base:
	"""Managed Python peer for a Python-backed desktop shim class."""

	def __init__(self, *args, **kwargs):
		if "_extera_java_instance" not in self.__dict__:
			self._initialize_java_instance(args, kwargs)

	def _initialize_java_instance(self, args=(), kwargs=None):
		java_class = type(self).__dict__.get("__extera_java_class__")
		if java_class is None:
			self.__dict__["_extera_java_instance"] = self
			return tuple(args)
		if not isinstance(java_class, type):
			raise TypeError("Desktop class proxies require a Python-backed base class")
		constructor_args = tuple(args)
		for name, spec in _matching_constructor(type(self), "preconstructor", constructor_args):
			method = inspect_static(type(self), name)
			replacement = method.__get__(type(self), type(self))(*constructor_args)
			if replacement is not None:
				if isinstance(replacement, (list, tuple)):
					constructor_args = tuple(replacement)
				elif len(constructor_args) == 1:
					constructor_args = (replacement,)
				else:
					raise TypeError("A preconstructor must return a sequence for multiple arguments")
				break
		proxy_class = type(self).__dict__.get("__extera_proxy_class__", java_class)
		instance = proxy_class.__new__(proxy_class)
		self.__dict__["_extera_java_instance"] = instance
		_peers.attach(instance, self)
		_retain_peer(instance, self)
		try:
			java_class.__init__(instance, *constructor_args, **(kwargs or {}))
		except BaseException:
			_peers.detach(instance)
			self.__dict__.pop("_extera_java_instance", None)
			raise
		self.__dict__["_extera_constructor_args"] = constructor_args
		return constructor_args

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
		cls.__extera_proxy_class__ = _build_desktop_proxy_class(cls, java_class,
			custom_name)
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
		constructor_args = peer._initialize_java_instance(args)
		initializer = cls.__init__
		peer_args = args if init_args is None else tuple(init_args)
		if initializer is not Base.__init__:
			initializer(peer, *peer_args)
		else:
			Base.__init__(peer, *peer_args)
		for name, _spec in _matching_constructor(cls, "constructor", constructor_args):
			getattr(peer, name)(*constructor_args)
		post_init = getattr(peer, "on_post_init", None)
		if callable(post_init):
			post_init(*constructor_args)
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
		_retain_peer(instance, peer)
		if init_args is not None:
			initializer = cls.__init__
			if initializer is not Base.__init__:
				initializer(peer, *init_args)
		return peer

	def jrelease(self):
		instance = self.__dict__.pop("_extera_java_instance", None)
		if instance is not None and instance is not self:
			_peers.detach(instance)
			try:
				del instance._extera_peer_owner
			except (AttributeError, TypeError):
				pass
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
		for python_name, spec in _collect_specs(type(self), {"method"}):
			if name == (spec.java_name or python_name):
				return object.__getattribute__(self, python_name)
		return getattr(instance, name)


def _method_arity(python_method, spec):
	if spec.arg_types:
		return len(spec.arg_types)
	try:
		parameters = tuple(inspect.signature(python_method).parameters.values())
	except (TypeError, ValueError):
		return None
	return max(0, len(parameters) - 1)


def _matches_type(value, java_type):
	return _type_match_score(value, java_type) is not None


def _type_match_score(value, java_type):
	if java_type in ("java.lang.Object", "Object", "object"):
		return 100
	if java_type in ("boolean", "java.lang.Boolean", "Boolean"):
		return 0 if isinstance(value, bool) else None
	if java_type in ("int", "byte", "short", "long", "java.lang.Integer", "java.lang.Long"):
		return 0 if isinstance(value, int) and not isinstance(value, bool) else None
	if java_type in ("float", "double", "java.lang.Float", "java.lang.Double"):
		return 0 if isinstance(value, (int, float)) and not isinstance(value, bool) else None
	if java_type in ("java.lang.String", "String", "str"):
		return 0 if isinstance(value, str) else None
	try:
		from hook_utils import find_class
		candidate = find_class(java_type)
		target = getattr(candidate, "_target", candidate)
		if not isinstance(target, type) or not isinstance(value, target):
			return None
		return type(value).__mro__.index(target) if target in type(value).__mro__ else 10
	except (ImportError, TypeError):
		return None


def _matching_constructor(cls, kind, args):
	result = []
	for name, spec in _collect_specs(cls, {kind}):
		function = vars(cls).get(name)
		arity = _method_arity(function, spec) if function is not None else None
		if arity is not None and arity != len(args):
			continue
		score = 0
		if spec.arg_types:
			type_scores = [_type_match_score(value, java_type)
				for value, java_type in zip(args, spec.arg_types)]
			if any(item is None for item in type_scores):
				continue
			score = sum(type_scores)
		result.append((score, name, spec))
	if not result:
		return []
	result.sort(key=lambda item: item[0])
	return [(result[0][1], result[0][2])]


def _build_desktop_proxy_class(peer_class, java_class, custom_name):
	methods = _collect_specs(peer_class,
		{"override", "method", "mvel_method", "mvel_override"})
	groups = {}
	for python_name, spec in methods:
		groups.setdefault(spec.java_name or python_name, []).append((python_name, spec))
	namespace = {"__module__": java_class.__module__}
	proxy_ref = {}
	for name, value in vars(peer_class).items():
		if not isinstance(value, _Field):
			continue
		def getter(instance, __name=name):
			peer = _peers.find(instance)
			if peer is None:
				return None
			return getattr(peer, __name)
		def setter(instance, value, __name=name):
			peer = _peers.find(instance)
			if peer is None:
				raise RuntimeError("The desktop proxy has no attached Python peer")
			setattr(peer, __name, value)
		namespace[name] = property(getter, setter)
		for kind, method_name, _modifiers in value.methods:
			selected = method_name or (("get" if kind == "get" else "set")
				+ name[:1].upper() + name[1:])
			if kind == "get":
				def accessor_get(instance, __name=name):
					peer = _peers.find(instance)
					if peer is None:
						raise RuntimeError("The desktop proxy has no attached Python peer")
					return getattr(peer, __name)
				namespace[selected] = accessor_get
			elif kind == "set":
				def accessor_set(instance, field_value, __name=name):
					peer = _peers.find(instance)
					if peer is None:
						raise RuntimeError("The desktop proxy has no attached Python peer")
					setattr(peer, __name, field_value)
					return None
				namespace[selected] = accessor_set
	for java_name, candidates in groups.items():
		def dispatch(instance, *args, __java_name=java_name,
				__candidates=tuple(candidates), **kwargs):
			peer = _peers.find(instance)
			if peer is None:
				return getattr(super(proxy_ref["class"], instance), __java_name)(*args, **kwargs)
			matches = []
			for python_name, spec in __candidates:
				function = inspect_static(peer_class, python_name)
				arity = _method_arity(function, spec)
				if arity is not None and arity != len(args):
					continue
				score = 0
				if spec.arg_types:
					type_scores = [_type_match_score(value, java_type)
						for value, java_type in zip(args, spec.arg_types)]
					if any(item is None for item in type_scores):
						continue
					score = sum(type_scores)
				matches.append((score, python_name))
			if not matches:
				raise TypeError(f"No desktop proxy overload for {__java_name} with {len(args)} arguments")
			matches.sort(key=lambda item: item[0])
			return getattr(peer, matches[0][1])(*args, **kwargs)
		dispatch.__name__ = java_name
		namespace[java_name] = dispatch
	proxy_name = custom_name or f"{java_class.__name__}_{peer_class.__name__}_DesktopProxy"
	proxy = type(proxy_name, (java_class,), namespace)
	proxy_ref["class"] = proxy
	return proxy


def inspect_static(cls, name):
	value = inspect.getattr_static(cls, name)
	return value.__func__ if isinstance(value, (staticmethod, classmethod)) else value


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
			java_instance = self.java
			proxy_class = type(self).__dict__.get("__extera_proxy_class__")
			if proxy_class is not None and isinstance(java_instance, proxy_class):
				parent = super(proxy_class, java_instance)
				return getattr(parent, method_spec.java_name or __python_name)(*args, **kwargs)
			return getattr(java_instance, method_spec.java_name or __python_name)(*args, **kwargs)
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
