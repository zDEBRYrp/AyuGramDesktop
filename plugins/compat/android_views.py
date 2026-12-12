"""Serializable Android view subset used by plugin dialogs on Desktop."""

from __future__ import annotations

from itertools import count


_ids = count(1)


class JavaText(str):
	"""Text value with the java.lang.CharSequence.toString() method."""
	def toString(self):
		return str(self)


class Gravity:
	NO_GRAVITY = 0
	LEFT = 3
	RIGHT = 5
	CENTER_HORIZONTAL = 1
	FILL_HORIZONTAL = 7
	TOP = 0x30
	BOTTOM = 0x50
	CENTER_VERTICAL = 0x10
	FILL_VERTICAL = 0x70
	CENTER = CENTER_HORIZONTAL | CENTER_VERTICAL
	FILL = FILL_HORIZONTAL | FILL_VERTICAL
	START = 0x00800003
	END = 0x00800005
	HORIZONTAL_GRAVITY_MASK = 0x7
	VERTICAL_GRAVITY_MASK = 0x70


class _LayoutParams:
	MATCH_PARENT = -1
	WRAP_CONTENT = -2

	def __init__(self, width=WRAP_CONTENT, height=WRAP_CONTENT):
		self.width = _dimension(width)
		self.height = _dimension(height)
		self.margins = [0, 0, 0, 0]
		self.gravity = Gravity.NO_GRAVITY

	def setMargins(self, left, top, right, bottom):
		self.margins = [_dimension(value) for value in (left, top, right, bottom)]


def _dimension(value):
	if isinstance(value, bool) or not isinstance(value, int):
		raise TypeError("Android layout dimensions must be integers")
	return value


def _listener(listener, method):
	if listener is None:
		return None
	callback = getattr(listener, method, None)
	if not callable(callback):
		raise TypeError(f"listener must implement {method}")
	return callback


class View:
	_view_type = "view"
	VISIBLE = 0
	INVISIBLE = 4
	GONE = 8
	NO_ID = -1

	class MeasureSpec:
		UNSPECIFIED = 0
		EXACTLY = 1 << 30
		AT_MOST = 2 << 30

		@staticmethod
		def makeMeasureSpec(size, mode):
			return (int(size) & 0x3FFFFFFF) | (int(mode) & 0xC0000000)

		@staticmethod
		def getSize(measure_spec):
			return int(measure_spec) & 0x3FFFFFFF

		@staticmethod
		def getMode(measure_spec):
			return int(measure_spec) & 0xC0000000

	class OnClickListener:
		def onClick(self, view):
			raise NotImplementedError

	class OnLongClickListener:
		def onLongClick(self, view):
			raise NotImplementedError

	def __init__(self, context=None):
		self.context = context
		self.view_id = next(_ids)
		self.visibility = self.VISIBLE
		self.enabled = True
		self.padding = [0, 0, 0, 0]
		self.layout_params = None
		self.click_listener = None
		self.long_click_listener = None
		self.background_color = None
		self.background_set = False
		self.background_drawable = None
		self.alpha = 1.0
		self.scale_x = 1.0
		self.scale_y = 1.0
		self.translation_x = 0.0
		self.translation_y = 0.0
		self._dialog_builder = None

	def setVisibility(self, visibility):
		if visibility not in (self.VISIBLE, self.INVISIBLE, self.GONE):
			raise ValueError("Unknown Android view visibility")
		self.visibility = visibility
		self._changed(visibility=visibility)

	def getVisibility(self):
		return self.visibility

	def getContext(self):
		return self.context

	def requestLayout(self):
		return None

	def setAlpha(self, alpha):
		self.alpha = _float_value(alpha, "alpha")
		self._changed(alpha=self.alpha)

	def setScaleX(self, scale):
		self.scale_x = _float_value(scale, "scaleX")
		self._changed(scale_x=self.scale_x)

	def setScaleY(self, scale):
		self.scale_y = _float_value(scale, "scaleY")
		self._changed(scale_y=self.scale_y)

	def setTranslationX(self, translation):
		self.translation_x = _float_value(translation, "translationX")
		self._changed(translation_x=self.translation_x)

	def setTranslationY(self, translation):
		self.translation_y = _float_value(translation, "translationY")
		self._changed(translation_y=self.translation_y)

	def setBackground(self, drawable):
		self.background_drawable = drawable
		self.background_set = drawable is not None
		self._changed(background=self._drawable_descriptor(drawable),
			background_set=self.background_set)

	def animate(self):
		return _ViewPropertyAnimator(self)

	def setNestedScrollingEnabled(self, _enabled):
		return None

	@staticmethod
	def _drawable_descriptor(drawable):
		if drawable is None:
			return None
		result = {"type": drawable.__class__.__name__}
		for key in ("shape", "color", "stroke", "corner_radius", "corner_radii"):
			value = getattr(drawable, key, None)
			if value is not None:
				result[key] = list(value) if isinstance(value, tuple) else value
		return result

	def onMeasure(self, width_measure_spec, height_measure_spec):
		self.setMeasuredDimension(
			self.MeasureSpec.getSize(width_measure_spec),
			self.MeasureSpec.getSize(height_measure_spec))

	def setMeasuredDimension(self, width, height):
		self.measured_width = int(width)
		self.measured_height = int(height)

	def getMeasuredWidth(self):
		return getattr(self, "measured_width", 0)

	def getMeasuredHeight(self):
		return getattr(self, "measured_height", 0)

	def setEnabled(self, enabled):
		if type(enabled) is not bool:
			raise TypeError("enabled must be a boolean")
		self.enabled = enabled
		self._changed(enabled=enabled)

	def isEnabled(self):
		return self.enabled

	def setPadding(self, left, top, right, bottom):
		self.padding = [_dimension(value) for value in (left, top, right, bottom)]
		self._changed(padding=self.padding)

	def setBackgroundColor(self, color):
		self.background_color = _color(color)
		self.background_set = True
		self._changed(background_color=self.background_color)

	def setLayoutParams(self, params):
		if not isinstance(params, _LayoutParams):
			raise TypeError("layout params must be ViewGroup.LayoutParams")
		self.layout_params = params
		self._changed(layout=self._layout())

	def getLayoutParams(self):
		return self.layout_params

	def setOnClickListener(self, listener):
		self.click_listener = _listener(listener, "onClick") if listener else None
		self.clickable = self.click_listener is not None
		self._changed(clickable=self.clickable)

	def setOnLongClickListener(self, listener):
		self.long_click_listener = (_listener(listener, "onLongClick")
			if listener else None)

	def setClickable(self, clickable):
		if type(clickable) is not bool:
			raise TypeError("clickable must be a boolean")
		self.clickable = clickable

	def performClick(self):
		if self.enabled and self.click_listener:
			self.click_listener(self)
			return True
		return False

	def performLongClick(self):
		if self.enabled and self.long_click_listener:
			return bool(self.long_click_listener(self))
		return False

	def _layout(self):
		params = self.layout_params
		if params is None:
			return None
		return {"width": params.width, "height": params.height,
			"margins": list(params.margins),
			"weight": getattr(params, "weight", 0.0),
			"gravity": params.gravity}

	def _serialize_fields(self):
		return {"alpha": self.alpha, "scale_x": self.scale_x,
			"scale_y": self.scale_y, "translation_x": self.translation_x,
			"translation_y": self.translation_y,
			"background": self._drawable_descriptor(self.background_drawable)}

	def serialize(self, builder=None, depth=0):
		if depth > 32:
			raise ValueError("Android dialog view nesting exceeds 32 levels")
		self._dialog_builder = builder
		result = {"id": self.view_id, "type": self._view_type,
			"visibility": self.visibility, "enabled": self.enabled,
			"padding": list(self.padding), "layout": self._layout(),
			"background_color": self.background_color,
			"background_set": self.background_set}
		result.update(self._serialize_fields())
		return result

	def _changed(self, **values):
		if self._dialog_builder is not None:
			self._dialog_builder._view_changed(self, values)


class ViewGroup(View):
	_view_type = "frame_layout"
	LayoutParams = _LayoutParams

	def __init__(self, context=None):
		super().__init__(context)
		self.children = []

	def addView(self, child, params=None):
		if not isinstance(child, View):
			raise TypeError("addView expects an Android View")
		if len(self.children) >= 512:
			raise ValueError("Android dialog view has too many children")
		index = None
		if isinstance(params, int) and not isinstance(params, bool):
			index = params
			params = None
		if params is not None:
			child.setLayoutParams(params)
		if index is None:
			self.children.append(child)
		else:
			if not 0 <= index <= len(self.children):
				raise IndexError("Android child index is out of range")
			self.children.insert(index, child)
		if self._dialog_builder is not None:
			child.serialize(self._dialog_builder, 1)
			self._changed(children=self._serialize_children())

	def getChildCount(self):
		return len(self.children)

	def getChildAt(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("Android child index must be an integer")
		return self.children[index] if 0 <= index < len(self.children) else None

	def indexOfChild(self, child):
		try:
			return self.children.index(child)
		except ValueError:
			return -1


	def removeView(self, child):
		self.children.remove(child)
		self._changed(children=self._serialize_children())

	def removeViewAt(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("Android child index must be an integer")
		del self.children[index]
		self._changed(children=self._serialize_children())

	def bringChildToFront(self, child):
		index = self.indexOfChild(child)
		if index < 0:
			return
		self.children.append(self.children.pop(index))
		self._changed(children=self._serialize_children())

	def removeAllViews(self):
		self.children.clear()
		self._changed(children=[])

	def _serialize_children(self):
		return [child.serialize(self._dialog_builder, 1)
			for child in self.children]

	def serialize(self, builder=None, depth=0):
		result = super().serialize(builder, depth)
		result["children"] = [child.serialize(builder, depth + 1)
			for child in self.children]
		return result


class _ViewPropertyAnimator:
	def __init__(self, view):
		self._view = view
		self._properties = {}
		self._duration = 0
		self._interpolator = None

	def alpha(self, value):
		self._properties["alpha"] = value
		return self

	def scaleX(self, value):
		self._properties["scale_x"] = value
		return self

	def scaleY(self, value):
		self._properties["scale_y"] = value
		return self

	def translationX(self, value):
		self._properties["translation_x"] = value
		return self

	def translationY(self, value):
		self._properties["translation_y"] = value
		return self

	def setDuration(self, duration):
		if isinstance(duration, bool) or not isinstance(duration, int) or duration < 0:
			raise ValueError("animation duration must be a non-negative integer")
		self._duration = duration
		return self

	def setInterpolator(self, interpolator):
		self._interpolator = interpolator
		return self

	def start(self):
		for name, value in self._properties.items():
			getattr(self._view, "set" + {
				"alpha": "Alpha", "scale_x": "ScaleX", "scale_y": "ScaleY",
				"translation_x": "TranslationX", "translation_y": "TranslationY",
			}[name])(value)
		return self

	def cancel(self):
		self._properties.clear()
		return self


def _float_value(value, name):
	if isinstance(value, bool) or not isinstance(value, (int, float)):
		raise TypeError(f"{name} must be numeric")
	return float(value)


class LinearLayout(ViewGroup):
	_view_type = "linear_layout"
	HORIZONTAL = 0
	VERTICAL = 1

	class LayoutParams(_LayoutParams):
		def __init__(self, width=_LayoutParams.WRAP_CONTENT,
				height=_LayoutParams.WRAP_CONTENT, weight=0):
			super().__init__(width, height)
			self.weight = float(weight)

	def __init__(self, context=None):
		super().__init__(context)
		self.orientation = self.VERTICAL

	def setOrientation(self, orientation):
		if orientation not in (self.HORIZONTAL, self.VERTICAL):
			raise ValueError("Unknown LinearLayout orientation")
		self.orientation = orientation
		self._changed(orientation=orientation)

	def getOrientation(self):
		return self.orientation

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "orientation": self.orientation}


class FrameLayout(ViewGroup):
	pass


class ScrollView(FrameLayout):
	_view_type = "scroll_view"

	def __init__(self, context=None):
		super().__init__(context)
		self.fill_viewport = False

	def setFillViewport(self, fill):
		self.fill_viewport = bool(fill)

	def setVerticalScrollBarEnabled(self, enabled):
		self.vertical_scrollbar_enabled = bool(enabled)

	def addView(self, child, params=None):
		if self.children:
			raise ValueError("ScrollView can contain only one direct child")
		super().addView(child, params)


class BackupImageView(View):
	_view_type = "image_view"

	def __init__(self, context=None):
		super().__init__(context)
		self.round_radius = 0
		self.image_token = None

	def setRoundRadius(self, radius):
		if isinstance(radius, bool) or not isinstance(radius, int):
			raise TypeError("image round radius must be an integer")
		self.round_radius = max(0, radius)
		self._changed(round_radius=self.round_radius)

	def setImageToken(self, *token):
		self.image_token = tuple(token)
		self._changed(image_token=list(token))

	def setImage(self, location, *args):
		document = getattr(location, "document", None)
		self.setImageToken("document", getattr(document, "id", None))

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "round_radius": self.round_radius,
			"image_token": list(self.image_token) if self.image_token else None}


class ImageView(View):
	"""Serializable Android image view used by plugin dialogs."""
	_view_type = "image_view"

	class ScaleType:
		MATRIX = 0
		FIT_XY = 1
		FIT_START = 2
		FIT_CENTER = 3
		FIT_END = 4
		CENTER = 5
		CENTER_CROP = 6
		CENTER_INSIDE = 7

	def __init__(self, context=None):
		super().__init__(context)
		self.drawable = None
		self.scale_type = self.ScaleType.FIT_CENTER
		self.color_filter = None

	def setImageDrawable(self, drawable):
		self.drawable = drawable
		self._changed(image_drawable=drawable.__class__.__name__ if drawable else None)

	def setImageResource(self, resource):
		self.drawable = ("resource", int(resource))
		self._changed(image_drawable={"resource": int(resource)})

	def setScaleType(self, scale_type):
		if scale_type not in vars(self.ScaleType).values():
			raise ValueError("Unknown ImageView scale type")
		self.scale_type = int(scale_type)
		self._changed(scale_type=self.scale_type)

	def setColorFilter(self, color, mode=None):
		self.color_filter = (_color(color), mode)
		self._changed(color_filter=self.color_filter[0])

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "scale_type": self.scale_type,
			"image_drawable": (self.drawable.__class__.__name__
				if self.drawable is not None and not isinstance(self.drawable, tuple)
				else self.drawable)}


class TextView(View):
	_view_type = "text_view"

	def __init__(self, context=None):
		super().__init__(context)
		self.text = ""
		self.hint = ""
		self.text_color = None
		self.hint_color = None
		self.link_text_color = None
		self.text_size = 14.0
		self.gravity = 0
		self.movement_method = None
		self.ellipsize = None
		self.line_spacing_extra = 0.0
		self.line_spacing_multiplier = 1.0
		self.clickable = False
		self.typeface = None

	def setText(self, text):
		self.text = str(text)
		self._changed(text=self.text)

	def getText(self):
		return JavaText(self.text)

	def append(self, text):
		self.setText(self.text + str(text))

	def setHint(self, hint):
		self.hint = str(hint)
		self._changed(hint=self.hint)

	def getHint(self):
		return self.hint

	def setTextColor(self, color):
		self.text_color = _color(color)
		self._changed(text_color=self.text_color)

	def setHintTextColor(self, color):
		self.hint_color = _color(color)
		self._changed(hint_color=self.hint_color)

	def setLinkTextColor(self, color):
		self.link_text_color = _color(color)
		self._changed(link_text_color=self.link_text_color)

	def setTextSize(self, *args):
		value = args[-1]
		if isinstance(value, bool) or not isinstance(value, (int, float)):
			raise TypeError("text size must be numeric")
		self.text_size = float(value)
		self._changed(text_size=self.text_size)

	def setGravity(self, gravity):
		self.gravity = int(gravity)
		self._changed(gravity=self.gravity)

	def setTypeface(self, typeface, style=None):
		self.typeface = (typeface, style) if style is not None else typeface
		self._changed(typeface=self.typeface)

	def setMovementMethod(self, method):
		self.movement_method = method
		self._changed(links_enabled=method is not None)

	def setEllipsize(self, where):
		self.ellipsize = where
		self._changed(ellipsize=where)

	def setLineSpacing(self, add, multiplier):
		if (isinstance(add, bool) or not isinstance(add, (int, float))
				or isinstance(multiplier, bool)
				or not isinstance(multiplier, (int, float))):
			raise TypeError("line spacing values must be numeric")
		self.line_spacing_extra = float(add)
		self.line_spacing_multiplier = float(multiplier)
		self._changed(line_spacing_extra=self.line_spacing_extra,
			line_spacing_multiplier=self.line_spacing_multiplier)

	def setTextIsSelectable(self, selectable):
		self.setClickable(bool(selectable))

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "text": self.text, "hint": self.hint,
			"text_color": self.text_color, "hint_color": self.hint_color,
			"link_text_color": self.link_text_color,
			"links_enabled": self.movement_method is not None,
			"line_spacing_extra": self.line_spacing_extra,
			"line_spacing_multiplier": self.line_spacing_multiplier,
			"text_size": self.text_size, "gravity": self.gravity,
			"typeface": self.typeface,
			"clickable": self.clickable}


class EditText(TextView):
	_view_type = "edit_text"

	def __init__(self, context=None):
		super().__init__(context)
		self.input_type = 0
		self.single_line = False

	def setInputType(self, input_type):
		self.input_type = int(input_type)
		self._changed(input_type=self.input_type)

	def getInputType(self):
		return self.input_type

	def setSingleLine(self, single_line=True):
		self.single_line = bool(single_line)
		self._changed(single_line=self.single_line)

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "input_type": self.input_type,
			"single_line": self.single_line}


class CompoundButton(TextView):
	_view_type = "check_box"

	class OnCheckedChangeListener:
		def onCheckedChanged(self, button, checked):
			raise NotImplementedError

	def __init__(self, context=None):
		super().__init__(context)
		self.checked = False
		self.checked_listener = None
		self.button_tint = None

	def setChecked(self, checked):
		if type(checked) is not bool:
			raise TypeError("checked must be a boolean")
		changed = checked != self.checked
		self.checked = checked
		self._changed(checked=checked)
		if changed and self.checked_listener:
			self.checked_listener(self, checked)

	def isChecked(self):
		return self.checked

	def toggle(self):
		self.setChecked(not self.checked)

	def setOnCheckedChangeListener(self, listener):
		self.checked_listener = (_listener(listener, "onCheckedChanged")
			if listener else None)

	def setButtonTintList(self, tint):
		self.button_tint = tint

	def _serialize_fields(self):
		button_tint = None
		if isinstance(self.button_tint, ColorStateList):
			button_tint = {"states": [list(state) for state in self.button_tint.states],
				"colors": list(self.button_tint.colors)}
		return {**super()._serialize_fields(), "checked": self.checked,
			"button_tint": button_tint}


class CheckBox(CompoundButton):
	pass


class Button(TextView):
	_view_type = "button"

	def __init__(self, context=None):
		super().__init__(context)
		self.clickable = True


class ColorStateList:
	def __init__(self, states, colors):
		if len(states) != len(colors):
			raise ValueError("states and colors must have the same length")
		self.states = tuple(tuple(state) for state in states)
		self.colors = tuple(_color(color) for color in colors)


class Toast:
	LENGTH_SHORT = 0
	LENGTH_LONG = 1

	def __init__(self, text, duration=LENGTH_SHORT):
		self.text = str(text)
		self.duration = duration

	@classmethod
	def makeText(cls, context, text, duration):
		if duration not in (cls.LENGTH_SHORT, cls.LENGTH_LONG):
			raise ValueError("Unknown Toast duration")
		return cls(text, duration)

	def show(self):
		from desktop_effects import emit_effect
		duration = 3500 if self.duration == self.LENGTH_LONG else 2000
		emit_effect({"type": "bulletin", "text": self.text,
			"duration": duration})


def _color(value):
	if isinstance(value, bool) or not isinstance(value, int):
		raise TypeError("Android color must be an integer")
	return value & 0xFFFFFFFF
