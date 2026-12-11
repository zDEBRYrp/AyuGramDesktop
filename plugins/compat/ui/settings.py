"""Declarative settings rows understood by the desktop plugin bridge."""

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class Header:
    text: str
    type: str = field(default="header", init=False)


@dataclass
class Divider:
    text: Optional[str] = None
    type: str = field(default="divider", init=False)


@dataclass
class Text:
    text: str
    subtext: Optional[str] = None
    icon: Optional[str] = None
    accent: bool = False
    red: bool = False
    on_click: Optional[Callable] = field(default=None, repr=False, compare=False)
    create_sub_fragment: Optional[Callable] = field(default=None, repr=False, compare=False)
    on_long_click: Optional[Callable] = field(default=None, repr=False, compare=False)
    link_alias: Optional[str] = None
    type: str = field(default="text", init=False)


@dataclass
class Input:
    key: str
    text: str
    default: str = ""
    subtext: Optional[str] = None
    icon: Optional[str] = None
    on_change: Optional[Callable] = field(default=None, repr=False, compare=False)
    on_long_click: Optional[Callable] = field(default=None, repr=False, compare=False)
    link_alias: Optional[str] = None
    type: str = field(default="input", init=False)


@dataclass
class Switch:
    key: str
    text: str
    default: bool
    subtext: Optional[str] = None
    icon: Optional[str] = None
    on_change: Optional[Callable] = field(default=None, repr=False, compare=False)
    on_long_click: Optional[Callable] = field(default=None, repr=False, compare=False)
    link_alias: Optional[str] = None
    type: str = field(default="switch", init=False)


@dataclass
class Selector:
    key: str
    text: str
    default: int
    items: list[str]
    icon: Optional[str] = None
    on_change: Optional[Callable] = field(default=None, repr=False, compare=False)
    on_long_click: Optional[Callable] = field(default=None, repr=False, compare=False)
    link_alias: Optional[str] = None
    type: str = field(default="selector", init=False)


@dataclass
class EditText:
    """Text setting shape used by newer exteraGram SDK plugins."""
    key: str
    hint: str
    default: str = ""
    multiline: bool = False
    max_length: int = 256
    mask: Optional[str] = None
    on_change: Optional[Callable] = field(default=None, repr=False, compare=False)
    type: str = field(default="edit_text", init=False)


@dataclass
class Custom:
    """A custom settings row backed by an Android view, factory, or UItem."""
    item: Any = field(default=None, repr=False, compare=False)
    view: Any = field(default=None, repr=False, compare=False)
    factory: Any = field(default=None, repr=False, compare=False)
    factory_args: Any = field(default=None, repr=False, compare=False)
    on_click: Optional[Callable] = field(default=None, repr=False, compare=False)
    on_long_click: Optional[Callable] = field(default=None, repr=False, compare=False)
    create_sub_fragment: Optional[Callable] = field(default=None, repr=False, compare=False)
    link_alias: Optional[str] = None
    type: str = field(default="custom", init=False)


def describe(row: Any) -> dict:
    if not isinstance(row, (Header, Divider, Text, Input, Switch, Selector, EditText, Custom)):
        raise TypeError(f"Unsupported plugin settings row: {type(row).__name__}")
    result = {name: value for name, value in vars(row).items()
        if not callable(value) and name not in {"item", "view", "factory", "factory_args"}}
    result["type"] = row.type
    result["has_on_click"] = callable(getattr(row, "on_click", None))
    if isinstance(row, Custom):
        if row.view is not None:
            serialize = getattr(row.view, "serialize", None)
            if not callable(serialize):
                raise TypeError("Custom setting view must be an Android View")
            result["view"] = serialize()
            result["custom_kind"] = "view"
        elif row.factory is not None:
            result["custom_kind"] = "factory"
        elif row.item is not None:
            result["custom_kind"] = "item"
            to_dict = getattr(row.item, "to_dict", None)
            if callable(to_dict):
                result["item"] = to_dict()
    return result
