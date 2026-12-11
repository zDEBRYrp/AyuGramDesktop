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
	DURATION_SHORT = 1500
	DURATION_LONG = 2750
	DURATION_PROLONG = 5000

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

	@classmethod
	def show_simple(cls, text, icon_res_id, fragment=None, duration=2500):
		# Desktop has no Android animation resources; preserve the message and
		# timing while ignoring the decorative resource identifier.
		return cls._show(text, "info", duration)

	@classmethod
	def show_two_line(cls, title, subtitle, icon_res_id, fragment=None,
			duration=3500):
		text = str(title) if not subtitle else f"{title}\n{subtitle}"
		return cls._show(text, "info", duration)

	@classmethod
	def show_copied_to_clipboard(cls, message=None, fragment=None):
		return cls._show(message or "Text copied to clipboard", "success", 2500)

	@classmethod
	def show_link_copied(cls, is_private_link_info=False, fragment=None):
		text = "Private link copied" if is_private_link_info else "Link copied"
		return cls._show(text, "success", 2500)

	@classmethod
	def show_file_saved_to_gallery(cls, is_video=False, amount=1, fragment=None):
		if isinstance(amount, bool) or not isinstance(amount, int) or amount < 1:
			raise ValueError("amount must be a positive integer")
		kind = "Videos" if is_video else "Photos"
		text = f"{amount} {kind.lower()} saved to gallery" if amount != 1 else (
			"Video saved to gallery" if is_video else "Photo saved to gallery")
		return cls._show(text, "success", 2500)

	@classmethod
	def show_file_saved_to_downloads(cls, file_type_enum_name="UNKNOWN",
			amount=1, fragment=None):
		if isinstance(amount, bool) or not isinstance(amount, int) or amount < 1:
			raise ValueError("amount must be a positive integer")
		kind = str(file_type_enum_name).replace("_", " ").lower()
		text = f"{amount} {kind} files saved to downloads" if amount != 1 else (
			f"{kind.capitalize()} saved to downloads")
		return cls._show(text, "success", 2500)

