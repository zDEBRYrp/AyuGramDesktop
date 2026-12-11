import unittest

from android_telegram import install_modules
install_modules()

from extera_utils.classes import (
	Base, JHelper, java_subclass, jfield, jgetmethod, jsetmethod, jmethod,
	joverload, joverride,
)
from java.util import ArrayList


class ExteraClassesTests(unittest.TestCase):
	def test_managed_peer_wraps_python_backed_base_and_calls_parent(self):
		@java_subclass(ArrayList)
		class CountingList(Base):
			added = jfield("int", default=0)

			@joverload("add", ["java.lang.Object"])
			def add_item(self, value):
				self.added += 1
				return super().add_item(value)

		peer = CountingList.new_instance()
		self.assertTrue(peer.add("one"))
		self.assertEqual(peer.added, 1)
		self.assertEqual(list(peer.java), ["one"])
		self.assertIs(CountingList.from_java(peer.java), peer)

	def test_decorators_keep_signature_metadata_and_aliases(self):
		@java_subclass(ArrayList)
		class Example(Base):
			@joverride("size")
			def size_override(self):
				return 0

			@jmethod("countItems", "int", [])
			def count_items(self):
				return len(self.java)

		specs = dict(Example._resolved_jmethods())
		self.assertEqual(specs["size_override"].java_name, "size")
		self.assertEqual(specs["count_items"].java_name, "countItems")
		self.assertIs(JHelper.Overload, joverload)

	def test_jfield_accessors_match_desktop_peer_values(self):
		@java_subclass(ArrayList)
		class Accessors(Base):
			count = jfield("int", default=4, methods=[
				jgetmethod(), jsetmethod()])

		peer = Accessors.new_instance()
		self.assertEqual(peer.getCount(), 4)
		peer.setCount(9)
		self.assertEqual(peer.count, 9)


	def test_mvel_declaration_fails_explicitly_when_invoked(self):
		from extera_utils.classes import jMVELmethod

		@java_subclass(ArrayList)
		class Example(Base):
			count = jMVELmethod(return_type="int", code="return 1;")

		with self.assertRaisesRegex(NotImplementedError, "DexMaker"):
			Example.new_instance().count()


if __name__ == "__main__":
	unittest.main()
