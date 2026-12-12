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

		peer = CountingList.new_instance(4)
		self.assertTrue(peer.add("one"))
		self.assertTrue(peer.java.add("two"))
		self.assertEqual(peer.added, 2)
		self.assertEqual(peer.java.added, 2)
		self.assertEqual(list(peer.java), ["one", "two"])
		self.assertIs(CountingList.from_java(peer.java), peer)
		raw_instance = peer.java
		self.assertTrue(peer.jrelease())
		self.assertIsNot(CountingList.from_java(raw_instance), peer)
		with self.assertRaises(ValueError):
			CountingList.new_instance(-1)

	def test_desktop_proxy_generates_extra_methods_and_constructor_hooks(self):
		from extera_utils.classes import jconstructor, jpreconstructor
		class Parent:
			def __init__(self, capacity):
				self.parent_capacity = capacity

		@java_subclass(Parent)
		class BuiltList(Base):
			capacity = jfield("int", default=-1)

			@jpreconstructor(["int"])
			def normalize_capacity(cls, capacity):
				return [max(0, capacity)]

			@jpreconstructor(["java.lang.Object"])
			def normalize_object(cls, value):
				return ["object"]

			@jpreconstructor(["java.lang.String"])
			def normalize_string(cls, value):
				return [value.strip()]

			@jconstructor(["int"])
			def remember_capacity(self, capacity):
				self.capacity = capacity

			@jmethod("description", "java.lang.String", [])
			def describe(self):
				return f"capacity={self.capacity}"

			@jmethod("select", "java.lang.String", ["java.lang.Object"])
			def select_object(self, value):
				return "object"

			@jmethod("select", "java.lang.String", ["java.lang.String"])
			def select_string(self, value):
				return "string"

		peer = BuiltList.new_instance(-4)
		self.assertEqual(peer.capacity, 0)
		self.assertEqual(peer.java.capacity, 0)
		self.assertEqual(peer.java.parent_capacity, 0)
		self.assertEqual(peer.java.description(), "capacity=0")
		self.assertEqual(peer.java.select("text"), "string")
		self.assertEqual(peer.java.select(42), "object")
		string_peer = BuiltList.new_instance("  name  ")
		self.assertEqual(string_peer.java.parent_capacity, "name")

	def test_decorators_keep_signature_metadata_and_aliases(self):
		@java_subclass(ArrayList)
		class Example(Base):
			@joverride("size")
			def size_override(self):
				return 0

			@jmethod("countItems", "int", [])
			def count_items(self):
				return len(self.java)

			@jmethod()
			def count_label(self, count: int) -> str:
				return str(count)

		specs = dict(Example._resolved_jmethods())
		self.assertEqual(specs["size_override"].java_name, "size")
		self.assertEqual(specs["count_items"].java_name, "countItems")
		self.assertEqual(specs["count_label"].arg_types, ("int",))
		self.assertEqual(specs["count_label"].return_type, "java.lang.String")
		self.assertIs(JHelper.Overload, joverload)

	def test_jfield_accessors_match_desktop_peer_values(self):
		@java_subclass(ArrayList)
		class Accessors(Base):
			count = jfield("int", default=4, methods=[
				jgetmethod(), jsetmethod()])

		peer = Accessors.new_instance()
		self.assertEqual(peer.getCount(), 4)
		self.assertEqual(peer.java.getCount(), 4)
		peer.setCount(9)
		self.assertEqual(peer.count, 9)
		peer.java.setCount(12)
		self.assertEqual(peer.count, 12)


	def test_mvel_methods_run_on_desktop_proxies(self):
		from extera_utils.classes import jMVELmethod, jMVELoverride

		@java_subclass(ArrayList)
		class Example(Base):
			calls = jfield("int", default=0)
			label = jMVELmethod(return_type="java.lang.String",
				arguments=[("prefix", "java.lang.String"), ("value", "int")],
				code='return prefix + ": value=" + value;')
			add = jMVELoverride(
				arguments=[("value", "java.lang.Object")],
				code="calls = calls + 1; return SUPER_add(value);")

		peer = Example.new_instance()
		self.assertEqual(peer.label("item", 7), "item: value=7")
		self.assertEqual(peer.java.label("item", 8), "item: value=8")
		self.assertTrue(peer.add("one"))
		self.assertTrue(peer.java.add("two"))
		self.assertEqual(peer.calls, 2)
		self.assertEqual(list(peer.java), ["one", "two"])


if __name__ == "__main__":
	unittest.main()
