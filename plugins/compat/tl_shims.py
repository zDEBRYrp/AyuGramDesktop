"""Python callback and TL base interfaces exposed to desktop plugins."""


class TLObject:
	"""Base type for the Python-backed Telegram request shims."""
	def getClass(self):
		from android_telegram import _JavaClassReflection
		return _JavaClassReflection(type(self))


class RequestDelegate:
	"""Callback interface used by Telegram ConnectionsManager requests."""
	def run(self, response, error):
		raise NotImplementedError("RequestDelegate.run must be implemented")
