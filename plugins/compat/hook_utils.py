"""Android reflection helpers exposed for clear desktop compatibility errors."""


def _unsupported(name):
	raise NotImplementedError(
		f"hook_utils.{name} resolves Java classes and requires the exteraGram Android/JVM runtime"
	)


def get_method(*args, **kwargs):
	return _unsupported("get_method")


def get_field(*args, **kwargs):
	return _unsupported("get_field")


def get_private_field(*args, **kwargs):
	return _unsupported("get_private_field")


def __getattr__(name):
	if name.startswith("__"):
		raise AttributeError(name)
	return lambda *args, **kwargs: _unsupported(name)
