"""Small, dependency-free formatter for exteraGram send_text markup."""

from __future__ import annotations

from html.parser import HTMLParser
import re


def _units(value):
	return len(value.encode("utf-16-le", "surrogatepass")) // 2


def _normalize_entities(entities):
	ordered = sorted(entities, key=lambda item: (item["offset"], -item["length"]))
	custom = [entity for entity in ordered if entity["type"] == "custom_emoji"]
	spans = [entity for entity in ordered if entity["type"] != "custom_emoji"]
	boundaries = sorted({point for entity in spans
		for point in (entity["offset"], entity["offset"] + entity["length"])})
	result = []
	for start, end in zip(boundaries, boundaries[1:]):
		active = []
		for entity in spans:
			if entity["offset"] <= start and entity["offset"] + entity["length"] >= end:
				tag = {"type": entity["type"]}
				for key in ("url", "language", "collapsed"):
					if key in entity:
						tag[key] = entity[key]
				if tag not in active:
					active.append(tag)
		if not active:
			continue
		if result and result[-1].get("tags") == active and result[-1]["offset"] + result[-1]["length"] == start:
			result[-1]["length"] += end - start
		else:
			result.append({"type": "tag_set", "offset": start,
				"length": end - start, "tags": active})
	result.extend(custom)
	return sorted(result, key=lambda item: (item["offset"], -item["length"]))


class _HtmlToEntities(HTMLParser):
	_TAGS = {
		"b": ("bold", None), "strong": ("bold", None),
		"i": ("italic", None), "em": ("italic", None),
		"u": ("underline", None),
		"s": ("strike", None), "del": ("strike", None),
		"strike": ("strike", None), "code": ("code", None),
		"pre": ("pre", "language"),
		"spoiler": ("spoiler", None), "tg-spoiler": ("spoiler", None),
		"blockquote": ("blockquote", "collapsed"),
		"a": ("text_link", "href"),
		"emoji": ("custom_emoji", "id"),
	}

	def __init__(self):
		super().__init__(convert_charrefs=True)
		self.parts = []
		self.entities = []
		self.stack = []
		self.text_offset = 0

	def handle_starttag(self, tag, attrs):
		info = self._TAGS.get(tag)
		if not info:
			return
		kind, attribute = info
		values = dict(attrs)
		extra = values.get(attribute, "") if attribute else ""
		if kind == "text_link" and not extra:
			return
		if kind == "custom_emoji" and not extra.isdigit():
			return
		if kind == "blockquote":
			extra = "collapsed" if ("collapsed" in values or "expandable" in values) else ""
		self.stack.append((tag, kind, extra, self.text_offset))

	def handle_startendtag(self, tag, attrs):
		self.handle_starttag(tag, attrs)
		self.handle_endtag(tag)

	def handle_endtag(self, tag):
		for index in range(len(self.stack) - 1, -1, -1):
			if self.stack[index][0] == tag:
				_, kind, extra, start = self.stack.pop(index)
				length = self.text_offset - start
				if length > 0:
					entity = {"type": kind, "offset": start, "length": length}
					if kind == "text_link":
						entity["url"] = extra
					elif kind == "custom_emoji":
						entity["document_id"] = int(extra)
					elif kind == "pre" and extra:
						entity["language"] = extra
					elif kind == "blockquote" and extra:
						entity["collapsed"] = True
					self.entities.append(entity)
				return

	def handle_data(self, data):
		self.parts.append(data)
		self.text_offset += _units(data)

	def result(self):
		self.close()
		return {"message": "".join(self.parts),
			"entities": _normalize_entities(self.entities)}


_MARKUP = re.compile(r"(?<!\\)(!?)\[([^\]]+)]\(([^)]+)\)|(?<!\\)(```|\|\||__|\*\*|\*|_|~|`)")
_DELIMS = {
	"*": ("italic", "italic"), "**": ("bold", "*"), "***": ("bold", "*"),
	"_": ("italic", "italic"), "__": ("underline", "underline"),
	"~": ("strike", "strike"), "||": ("spoiler", "spoiler"),
	"`": ("code", "code"), "```": ("pre", "pre"),
}


def _parse_markdown(source):
	parts = []
	entities = []
	stack = []
	offset = 0
	position = 0
	for match in _MARKUP.finditer(source):
		before = source[position:match.start()]
		# Backslash escapes one of the SDK's formatting delimiters.
		before = re.sub(r"\\([\\_*\[\]()~`|>!])", r"\1", before)
		parts.append(before)
		offset += _units(before)
		position = match.end()
		if match.group(2) is not None:
			label = match.group(2)
			url = match.group(3)
			start = offset
			parts.append(label)
			offset += _units(label)
			if match.group(1):
				parsed = re.fullmatch(r"tg://emoji\?id=(\d+)", url)
				if parsed:
					entities.append({"type": "custom_emoji", "offset": start,
						"length": _units(label), "document_id": int(parsed.group(1))})
				else:
					entities.append({"type": "text_link", "offset": start,
						"length": _units(label), "url": url})
			else:
				entities.append({"type": "text_link", "offset": start,
					"length": _units(label), "url": url})
			continue
		delim = match.group(4)
		kind, _ = _DELIMS[delim]
		if (not stack or stack[-1][0] != delim) and source.find(delim, match.end()) < 0:
			parts.append(delim)
			offset += _units(delim)
			continue
		if stack and stack[-1][0] == delim:
			_, opened_kind, start = stack.pop()
			length = offset - start
			if length:
				entities.append({"type": opened_kind, "offset": start, "length": length})
		else:
			stack.append((delim, kind, offset))
	while position < len(source):
		before = source[position:]
		before = re.sub(r"\\([\\_*\[\]()~`|>!])", r"\1", before)
		parts.append(before)
		offset += _units(before)
		position = len(source)
	return {"message": "".join(parts),
		"entities": _normalize_entities(entities)}


def parse_text(text, parse_mode):
	if not isinstance(text, str):
		raise TypeError("Message text must be a string")
	mode = parse_mode.lower()
	if mode == "html":
		parser = _HtmlToEntities()
		parser.feed(text)
		return parser.result()
	if mode == "markdown":
		return _parse_markdown(text)
	raise ValueError("parse_mode must be 'HTML' or 'Markdown'")
