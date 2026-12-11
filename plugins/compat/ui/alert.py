"""Desktop-backed implementation of exteraGram's AlertDialogBuilder."""

from __future__ import annotations

from itertools import count

from desktop_effects import emit_effect

ALERT_TYPE_MESSAGE = 0
ALERT_TYPE_LOADING = 1
ALERT_TYPE_SPINNER = 2
BUTTON_POSITIVE = -1
BUTTON_NEGATIVE = -2
BUTTON_NEUTRAL = -3

_ids = count(1)
_dialogs = {}


class _DesktopButton:
	def __init__(self, builder, button_type):
		self._builder = builder
		self._button_type = button_type

	def _update(self, **values):
		data = self._builder.buttons[self._button_type]
		data.update(values)
		if self._builder._dialog_id in _dialogs:
			emit_effect({"type": "update_alert_button",
				"dialog_id": self._builder._dialog_id,
				"which": self._button_type,
				**values})

	def set_text(self, text):
		self._update(text=str(text))

	def setText(self, text):
		self.set_text(text)

	def get_text(self):
		return self._builder.buttons[self._button_type]["text"]

	def getText(self):
		return self.get_text()

	def text(self):
		return self.get_text()

	def set_enabled(self, enabled):
		if type(enabled) is not bool:
			raise TypeError("enabled must be a boolean")
		self._update(enabled=enabled)

	def setEnabled(self, enabled):
		self.set_enabled(enabled)

	def is_enabled(self):
		return self._builder.buttons[self._button_type].get("enabled", True)

	def isEnabled(self):
		return self.is_enabled()

	def set_text_color(self, color):
		if isinstance(color, bool) or not isinstance(color, int):
			raise TypeError("text color must be a 32-bit ARGB integer")
		if not -(1 << 31) <= color <= 0xFFFFFFFF:
			raise ValueError("text color must be a 32-bit ARGB integer")
		self._update(text_color=color & 0xFFFFFFFF)

	def setTextColor(self, color):
		self.set_text_color(color)


class AlertDialogBuilder:
	ALERT_TYPE_MESSAGE = ALERT_TYPE_MESSAGE
	ALERT_TYPE_LOADING = ALERT_TYPE_LOADING
	ALERT_TYPE_SPINNER = ALERT_TYPE_SPINNER
	BUTTON_POSITIVE = BUTTON_POSITIVE
	BUTTON_NEGATIVE = BUTTON_NEGATIVE
	BUTTON_NEUTRAL = BUTTON_NEUTRAL

	def __init__(self, context=None, progress_style=ALERT_TYPE_MESSAGE,
			resources_provider=None):
		if progress_style not in (ALERT_TYPE_MESSAGE, ALERT_TYPE_LOADING,
				ALERT_TYPE_SPINNER):
			raise ValueError("Unknown AlertDialogBuilder progress style")
		self.progress_style = progress_style
		self.title = ""
		self.message = ""
		self.message_text_clickable = False
		self.items = []
		self.item_listener = None
		self.buttons = {}
		self.on_dismiss_listener = None
		self.on_cancel_listener = None
		self.on_back_listener = None
		self.cancelable = True
		self._dialog_id = None
		self._progress = 0
		self._button_views = {}
		self._view = None
		self._view_height = -2

	def set_title(self, title):
		self.title = str(title)
		return self

	def set_message(self, message):
		self.message = str(message)
		return self

	def set_message_text_view_clickable(self, clickable):
		if type(clickable) is not bool:
			raise TypeError("clickable must be a boolean")
		self.message_text_clickable = clickable
		return self

	def set_view(self, view, height=-2):
		from android_views import View
		if not isinstance(view, View):
			raise TypeError("set_view expects an Android View")
		if isinstance(height, bool) or not isinstance(height, int):
			raise TypeError("view height must be an Android layout dimension")
		self._view = view
		self._view_height = height
		return self

	def _view_changed(self, view, values):
		if self._dialog_id in _dialogs:
			emit_effect({"type": "update_alert_view",
				"dialog_id": self._dialog_id,
				"view_id": view.view_id, **values})

	def _find_view(self, view_id):
		if self._view is None:
			return None
		pending = [self._view]
		while pending:
			view = pending.pop()
			if view.view_id == view_id:
				return view
			pending.extend(getattr(view, "children", ()))
		return None

	def set_top_image(self, res_id, background_color):
		raise NotImplementedError(
			"Android drawable resources are unavailable in the Desktop dialog")

	def set_top_drawable(self, drawable, background_color):
		raise NotImplementedError(
			"Android Drawable objects cannot be rendered in the Desktop dialog")

	def set_top_animation(self, res_id, size, auto_repeat, background_color,
			layer_colors=None):
		raise NotImplementedError(
			"Android animation resources are unavailable in the Desktop dialog")

	def set_dim_enabled(self, enabled):
		raise NotImplementedError(
			"Android window dimming has no Desktop dialog equivalent")

	def set_dialog_button_color_key(self, theme_key):
		raise NotImplementedError(
			"Android theme color keys cannot be resolved by the Desktop dialog")

	def set_blurred_background(self, blur, blur_behind_if_possible=True):
		raise NotImplementedError(
			"Android background blur is unavailable in the Desktop dialog")

	def set_items(self, items, listener=None, icons=None):
		if not isinstance(items, (list, tuple)) or any(not isinstance(item, str) for item in items):
			raise TypeError("items must be a list of strings")
		if listener is not None and not callable(listener):
			raise TypeError("items listener must be callable or None")
		if icons is not None:
			if not isinstance(icons, (list, tuple)) or len(icons) != len(items):
				raise ValueError("icons must match the number of items")
			if any(isinstance(icon, bool) or not isinstance(icon, int)
					for icon in icons):
				raise TypeError("icons must contain Android resource IDs")
			if any(icons):
				raise NotImplementedError(
					"Android drawable resource IDs cannot be rendered on Desktop")
		self.items = list(items)
		self.item_listener = listener
		return self

	def _set_button(self, which, text, listener):
		if listener is not None and not callable(listener):
			raise TypeError("button listener must be callable or None")
		self.buttons[which] = {"text": str(text), "listener": listener}
		return self

	def set_positive_button(self, text, listener=None):
		return self._set_button(BUTTON_POSITIVE, text, listener)

	def set_negative_button(self, text, listener=None):
		return self._set_button(BUTTON_NEGATIVE, text, listener)

	def set_neutral_button(self, text, listener=None):
		return self._set_button(BUTTON_NEUTRAL, text, listener)

	def make_button_red(self, button_type):
		if button_type not in self.buttons:
			return self
		self.buttons[button_type]["text_color"] = 0xFFE53935
		if self._dialog_id in _dialogs:
			emit_effect({"type": "update_alert_button",
				"dialog_id": self._dialog_id,
				"which": button_type,
				"text_color": 0xFFE53935})
		return self

	def set_on_dismiss_listener(self, listener=None):
		if listener is not None and not callable(listener):
			raise TypeError("dismiss listener must be callable or None")
		self.on_dismiss_listener = listener
		return self

	def set_on_cancel_listener(self, listener=None):
		if listener is not None and not callable(listener):
			raise TypeError("cancel listener must be callable or None")
		self.on_cancel_listener = listener
		return self

	def set_on_back_button_listener(self, listener=None):
		if listener is not None and not callable(listener):
			raise TypeError("back listener must be callable or None")
		self.on_back_listener = listener
		return self

	def set_cancelable(self, cancelable):
		if type(cancelable) is not bool:
			raise TypeError("cancelable must be a boolean")
		self.cancelable = cancelable
		return self

	def set_canceled_on_touch_outside(self, cancel):
		return self.set_cancelable(cancel)

	def set_progress(self, progress):
		if self.progress_style == ALERT_TYPE_MESSAGE:
			raise RuntimeError("set_progress requires a progress dialog style")
		if isinstance(progress, bool) or not isinstance(progress, int) or not 0 <= progress <= 100:
			raise ValueError("progress must be an integer from 0 to 100")
		self._progress = progress
		if self._dialog_id in _dialogs:
			emit_effect({"type": "update_alert_progress",
				"dialog_id": self._dialog_id, "progress": progress})
		return self

	def create(self):
		return self

	def show(self):
		from plugin_settings import _plugin
		plugin = _plugin()
		if plugin is None:
			raise RuntimeError("AlertDialogBuilder must be shown from a plugin callback")
		if self._dialog_id is not None:
			raise RuntimeError("A dismissed dialog builder cannot be shown again")
		if self.progress_style != ALERT_TYPE_MESSAGE and (self.buttons or self.items):
			raise NotImplementedError("Progress dialog buttons and items are unavailable on Desktop")
		self._dialog_id = next(_ids)
		_dialogs[self._dialog_id] = (plugin, self)
		view = self._view.serialize(self) if self._view is not None else None
		buttons = []
		for which, data in self.buttons.items():
			button = {"which": which, "text": data["text"],
				"role": "negative" if which == BUTTON_NEGATIVE else "action"}
			if "text_color" in data:
				button["text_color"] = data["text_color"]
			buttons.append(button)
		for index, text in enumerate(self.items):
			buttons.append({"which": index, "text": text, "role": "item"})
		emit_effect({"type": "alert_dialog", "dialog_id": self._dialog_id,
			"title": self.title, "message": self.message, "buttons": buttons,
			"cancelable": self.cancelable, "progress_style": self.progress_style,
			"progress": self._progress,
			"message_text_clickable": self.message_text_clickable,
			"view": view, "view_height": self._view_height})
		return self

	def dismiss(self):
		if self._dialog_id is not None:
			emit_effect({"type": "dismiss_alert_dialog", "dialog_id": self._dialog_id})
		return self

	def get_dialog(self):
		return self if self._dialog_id in _dialogs else None

	def get_button(self, button_type):
		if (self.progress_style != ALERT_TYPE_MESSAGE
				or button_type not in self.buttons
				or self._dialog_id not in _dialogs):
			return None
		return self._button_views.setdefault(button_type,
			_DesktopButton(self, button_type))


def dispatch_action(dialog_id, which):
	entry = _dialogs.get(dialog_id)
	if entry is None:
		return {"delivered": False}
	plugin, builder = entry
	from runtime import _plugin_scope
	with _plugin_scope(plugin):
		if which in (BUTTON_POSITIVE, BUTTON_NEGATIVE, BUTTON_NEUTRAL):
			listener = builder.buttons.get(which, {}).get("listener")
		else:
			listener = builder.item_listener
		if listener:
			listener(builder, which)
	return {"delivered": True}


def dispatch_view_action(dialog_id, view_id, value=None):
	entry = _dialogs.get(dialog_id)
	if entry is None:
		return {"delivered": False}
	plugin, builder = entry
	view = builder._find_view(view_id)
	if view is None:
		return {"delivered": False}
	from runtime import _plugin_scope
	with _plugin_scope(plugin):
		from android_views import CompoundButton, EditText
		if isinstance(view, CompoundButton):
			if type(value) is not bool:
				raise TypeError("checkbox view action requires a boolean")
			view.setChecked(value)
		elif isinstance(view, EditText):
			if not isinstance(value, str):
				raise TypeError("edit-text view action requires text")
			view.text = value
		elif callable(view.click_listener):
			view.click_listener(view)
	return {"delivered": True}


def dispatch_closed(dialog_id, cancelled=False, back=False):
	entry = _dialogs.pop(dialog_id, None)
	if entry is None:
		return {"delivered": False}
	plugin, builder = entry
	builder._dialog_id = None
	from runtime import _plugin_scope
	with _plugin_scope(plugin):
		if back and builder.on_back_listener:
			builder.on_back_listener(builder, BUTTON_NEGATIVE)
		if cancelled and builder.on_cancel_listener:
			builder.on_cancel_listener(builder)
		if builder.on_dismiss_listener:
			builder.on_dismiss_listener(builder)
	return {"delivered": True}


def remove_plugin_dialogs(plugin):
	removed = []
	for dialog_id, (owner, builder) in tuple(_dialogs.items()):
		if owner is plugin:
			_dialogs.pop(dialog_id, None)
			builder._dialog_id = None
			removed.append(dialog_id)
	return removed
