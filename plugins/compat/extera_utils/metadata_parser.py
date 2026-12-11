"""exteraGram metadata-parser API backed by AyuGram's safe AST inspector."""

from __future__ import annotations

ALLOWED_KEYS = frozenset({
	"__id__", "__name__", "__description__", "__author__", "__version__",
	"__icon__", "__min_version__", "__requirements__", "__app_version__",
	"__sdk_version__", "__category__",
})


def get_metadata(file_path):
	"""Return plugin metadata without executing the source file."""
	from metadata import inspect_source
	return inspect_source(file_path).metadata
