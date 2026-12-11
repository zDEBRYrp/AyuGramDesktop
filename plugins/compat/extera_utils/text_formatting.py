"""exteraGram text-formatting API using AyuGram's Telegram entity bridge."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TLEntityType(Enum):
	CODE = "code"
	PRE = "pre"
	STRIKETHROUGH = "strikethrough"
	TEXT_LINK = "text_link"
	BOLD = "bold"
	ITALIC = "italic"
	UNDERLINE = "underline"
	SPOILER = "spoiler"
	CUSTOM_EMOJI = "custom_emoji"
	BLOCKQUOTE = "blockquote"

	@classmethod
	def from_(cls, entity):
		if isinstance(entity, RawEntity):
			return entity.type
		kind = getattr(entity, "kind", None)
		if kind is None:
			kind = type(entity).__name__.removeprefix("TL_messageEntity")
		kind = {
			"Strike": "strike", "TextUrl": "text_link",
			"CustomEmoji": "custom_emoji", "Blockquote": "blockquote",
			"Bold": "bold", "Italic": "italic", "Underline": "underline",
			"Code": "code", "Pre": "pre", "Spoiler": "spoiler",
		}.get(kind, kind)
		return next((item for item in cls if item.value == kind), None)


@dataclass
class RawEntity:
	type: TLEntityType
	offset: int
	length: int
	language: str | None = None
	url: str | None = None
	document_id: int | None = None
	collapsed: bool | None = None

	@property
	def TLRPC_ENTITIES_MAP(self):
		from org.telegram.tgnet import TLRPC
		return {
			TLEntityType.CODE: TLRPC.TL_messageEntityCode,
			TLEntityType.PRE: TLRPC.TL_messageEntityPre,
			TLEntityType.STRIKETHROUGH: TLRPC.TL_messageEntityStrike,
			TLEntityType.TEXT_LINK: TLRPC.TL_messageEntityTextUrl,
			TLEntityType.BOLD: TLRPC.TL_messageEntityBold,
			TLEntityType.ITALIC: TLRPC.TL_messageEntityItalic,
			TLEntityType.UNDERLINE: TLRPC.TL_messageEntityUnderline,
			TLEntityType.SPOILER: TLRPC.TL_messageEntitySpoiler,
			TLEntityType.CUSTOM_EMOJI: TLRPC.TL_messageEntityCustomEmoji,
			TLEntityType.BLOCKQUOTE: TLRPC.TL_messageEntityBlockquote,
		}

	def to_tlrpc_object(self):
		entity = self.TLRPC_ENTITIES_MAP[self.type]()
		entity.offset = self.offset
		entity.length = self.length
		for field in ("language", "url", "document_id", "collapsed"):
			value = getattr(self, field)
			if value is not None:
				setattr(entity, field, value)
		return entity


_KINDS = {
	"code": TLEntityType.CODE, "pre": TLEntityType.PRE,
	"strike": TLEntityType.STRIKETHROUGH, "text_link": TLEntityType.TEXT_LINK,
	"bold": TLEntityType.BOLD, "italic": TLEntityType.ITALIC,
	"underline": TLEntityType.UNDERLINE, "spoiler": TLEntityType.SPOILER,
	"custom_emoji": TLEntityType.CUSTOM_EMOJI, "blockquote": TLEntityType.BLOCKQUOTE,
}


def _raw_entities(entities):
	result = []
	for entity in entities:
		if entity.get("type") == "tag_set":
			for tag in entity["tags"]:
				kind = _KINDS.get(tag.get("type"))
				if kind is not None:
					result.append(RawEntity(kind, entity["offset"], entity["length"],
						language=tag.get("language"), url=tag.get("url"),
						collapsed=tag.get("collapsed")))
		elif entity.get("type") == "custom_emoji":
			result.append(RawEntity(TLEntityType.CUSTOM_EMOJI,
				entity["offset"], entity["length"],
				document_id=entity.get("document_id")))
	return sorted(result, key=lambda item: (item.offset, -item.length))


def parse_text(text: str, parse_mode="HTML", is_caption=False):
	if not isinstance(text, str):
		raise TypeError("Message text must be a string")
	if not isinstance(is_caption, bool):
		raise TypeError("is_caption must be a bool")
	key = "caption" if is_caption else "message"
	if not parse_mode:
		return {key: text, "entities": []}
	if not isinstance(parse_mode, str):
		raise TypeError("parse_mode must be a string or None")
	from text_formatting import parse_text as parse_desktop_text
	parsed = parse_desktop_text(text, parse_mode)
	return {key: parsed["message"], "entities": [
		item.to_tlrpc_object() for item in _raw_entities(parsed["entities"])]}


class HTML:
	@staticmethod
	def parse(text):
		from text_formatting import parse_text as parse_desktop_text
		parsed = parse_desktop_text(text, "HTML")
		return {"message": parsed["message"],
			"entities": _raw_entities(parsed["entities"])}

	@staticmethod
	def unparse(text, entities):
		return _serialize_entities(text, entities, markdown=False)


class Markdown:
	@staticmethod
	def parse(text, strict=False):
		if not isinstance(strict, bool):
			raise TypeError("strict must be a bool")
		from text_formatting import parse_text as parse_desktop_text
		parsed = parse_desktop_text(text, "Markdown")
		return {"message": parsed["message"],
			"entities": _raw_entities(parsed["entities"])}

	@staticmethod
	def unparse(text, entities):
		return _serialize_entities(text, entities, markdown=True)


def _serialize_entities(text, entities, *, markdown):
	if not isinstance(text, str):
		raise TypeError("Message text must be a string")
	# Convert native Telegram entities to the bridge's normalized entity format
	# and reuse its escaping/range handling in the reverse direction.
	from text_formatting import normalize_entities
	kinds = {
		TLEntityType.CODE: "code", TLEntityType.PRE: "pre",
		TLEntityType.STRIKETHROUGH: "strike", TLEntityType.TEXT_LINK: "text_link",
		TLEntityType.BOLD: "bold", TLEntityType.ITALIC: "italic",
		TLEntityType.UNDERLINE: "underline", TLEntityType.SPOILER: "spoiler",
		TLEntityType.CUSTOM_EMOJI: "custom_emoji", TLEntityType.BLOCKQUOTE: "blockquote",
	}
	converted = []
	for entity in entities:
		kind = TLEntityType.from_(entity)
		if kind is None:
			continue
		item = {"type": kinds[kind], "offset": entity.offset, "length": entity.length}
		for field in ("url", "language", "document_id", "collapsed"):
			if hasattr(entity, field):
				item[field] = getattr(entity, field)
		converted.append(item)
	segments = normalize_entities(converted)
	if markdown:
		return _unparse_markdown(text, segments)
	return _unparse_html(text, segments)


_HTML_TAGS = {
	"bold": ("<b>", "</b>"), "italic": ("<i>", "</i>"),
	"underline": ("<u>", "</u>"), "strike": ("<s>", "</s>"),
	"code": ("<code>", "</code>"), "spoiler": ("<spoiler>", "</spoiler>"),
	"pre": ("<pre>", "</pre>"), "blockquote": ("<blockquote>", "</blockquote>"),
}
_MD_TAGS = {
	"bold": ("**", "**"), "italic": ("_", "_"), "underline": ("__", "__"),
	"strike": ("~", "~"), "code": ("`", "`"), "spoiler": ("||", "||"),
	"pre": ("```\n", "\n```"), "blockquote": ("> ", ""),
}


def _python_index(text, utf16_offset):
	units = 0
	for index, char in enumerate(text):
		if units >= utf16_offset:
			return index
		units += 2 if ord(char) > 0xFFFF else 1
	return len(text) if units == utf16_offset else None


def _format_events(entities, markdown):
	from html import escape
	result = []
	tags = _MD_TAGS if markdown else _HTML_TAGS
	for entity in entities:
		if entity.get("type") == "tag_set":
			members = entity.get("tags", ())
		elif entity.get("type") == "custom_emoji":
			members = (entity,)
		else:
			continue
		for tag in members:
			kind = tag.get("type")
			start = entity["offset"]
			end = start + entity["length"]
			if kind == "text_link":
				url = tag.get("url", "")
				opening, closing = (("[", f"]({url})") if markdown else
					(f'<a href="{escape(url, quote=True)}">', "</a>"))
			elif kind == "custom_emoji":
				identifier = tag.get("document_id", entity.get("document_id", 0))
				opening, closing = (("![", f"](tg://emoji?id={identifier})") if markdown else
					(f'<emoji id="{identifier}">', "</emoji>"))
			else:
				pair = tags.get(kind)
				if pair is None:
					continue
				opening, closing = pair
				if not markdown and kind == "pre" and tag.get("language"):
					opening = f'<pre language="{escape(tag["language"], quote=True)}">'
				if not markdown and kind == "blockquote" and tag.get("collapsed"):
					opening = "<blockquote expandable>"
			start_priority = 1
			end_priority = 0
			result.append((start, start_priority, -entity["length"], opening))
			result.append((end, end_priority, entity["length"], closing))
	return sorted(result)


def _render_markup(text, entities, markdown):
	from html import escape
	result = []
	position = 0
	for offset, _priority, _span, token in _format_events(entities, markdown):
		index = _python_index(text, offset)
		if index is None or index < position:
			continue
		plain = text[position:index]
		result.append(re.sub(r"([\\_*\[\]()~`|>!])", r"\\\1", plain)
			if markdown else escape(plain, quote=False))
		result.append(token)
		position = index
	result.append(re.sub(r"([\\_*\[\]()~`|>!])", r"\\\1", text[position:])
			if markdown else escape(text[position:], quote=False))
	return "".join(result)


def _unparse_html(text, entities):
	return _render_markup(text, entities, False)


def _unparse_markdown(text, entities):
	return _render_markup(text, entities, True)


