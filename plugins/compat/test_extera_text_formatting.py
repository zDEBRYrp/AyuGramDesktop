import unittest

from android_telegram import install_modules
install_modules()

from extera_utils.text_formatting import HTML, Markdown, RawEntity, TLEntityType, parse_text


class ExteraTextFormattingTests(unittest.TestCase):
	def test_html_parse_returns_sdk_raw_entities_with_utf16_offsets(self):
		parsed = HTML.parse("<b>😀x</b>")
		self.assertEqual(parsed["message"], "😀x")
		self.assertEqual(len(parsed["entities"]), 1)
		entity = parsed["entities"][0]
		self.assertEqual((entity.type, entity.offset, entity.length),
			(TLEntityType.BOLD, 0, 3))
		self.assertEqual(TLEntityType.from_(entity.to_tlrpc_object()), TLEntityType.BOLD)

	def test_parse_text_returns_tlrpc_objects_and_caption_key(self):
		parsed = parse_text("**bold**", "Markdown", is_caption=True)
		self.assertEqual(parsed["caption"], "bold")
		self.assertNotIn("message", parsed)
		self.assertEqual(parsed["entities"][0].kind, "bold")

	def test_raw_entity_round_trip_to_html(self):
		entity = RawEntity(TLEntityType.TEXT_LINK, 0, 4, url="https://example.test")
		self.assertEqual(HTML.unparse("site", [entity]),
			'<a href="https://example.test">site</a>')

	def test_markdown_parser_accepts_strict_argument(self):
		self.assertEqual(Markdown.parse("**bold**", strict=True)["message"], "bold")


if __name__ == "__main__":
	unittest.main()
