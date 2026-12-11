"""Desktop-backed equivalents for exteraGram's lightweight bulletins."""
from desktop_effects import emit_effect


class _BulletinMeta(type):
	def __getattr__(cls, name):
		if name in {"showInfo", "showSuccess", "showError"}:
			return getattr(cls, {
				"showInfo": "show_info",
				"showSuccess": "show_success",
				"showError": "show_error",
			}[name])
		raise NotImplementedError(
			f"BulletinHelper.{name} is not implemented by AyuGram Desktop"
		)


class BulletinHelper(metaclass=_BulletinMeta):
	@staticmethod
	def _show(text, kind="info", duration=2500):
		if not isinstance(text, str):
			text = str(text)
		if not text:
			return False
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("duration must be an integer number of milliseconds")
		if duration < 0 or duration > 60000:
			raise ValueError("duration must be between 0 and 60000 milliseconds")
		emit_effect({"type": "bulletin", "text": text,
			"kind": kind, "duration": duration})
		return True

	@classmethod
	def show_info(cls, text, fragment=None, duration=2500):
		return cls._show(text, "info", duration)

	@classmethod
	def show_success(cls, text, fragment=None, duration=2500):
		return cls._show(text, "success", duration)

	@classmethod
	def show_error(cls, text, fragment=None, duration=3500):
		return cls._show(text, "error", duration)

