"""Import-compatible placeholder for Android Telegram bulletins."""


class _BulletinMeta(type):
	def __getattr__(cls, name):
		return cls._unsupported(name)


class BulletinHelper(metaclass=_BulletinMeta):
	@staticmethod
	def _unsupported(name):
		raise NotImplementedError(
			f"BulletinHelper.{name} displays an Android Telegram bulletin unavailable on Desktop"
		)
