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


class _FactoryInstance:
    def __init__(self, factory):
        self.java = factory


class SimpleSettingFactory:
    """Python implementation of exteraGram's high-level custom row factory."""

    def __init__(self, create_view, bind_view, *, is_clickable=False,
            is_shadow=False, create_item=None, on_click=None, on_long_click=None,
            attached_view=None, equals=None, content_equals=None):
        if not callable(create_view) or not callable(bind_view):
            raise TypeError("create_view and bind_view must be callable")
        for name, value in (("is_clickable", is_clickable), ("is_shadow", is_shadow)):
            if type(value) is not bool:
                raise TypeError(f"{name} must be a boolean")
        for name, callback in (("create_item", create_item), ("on_click", on_click),
                ("on_long_click", on_long_click), ("attached_view", attached_view),
                ("equals", equals), ("content_equals", content_equals)):
            if callback is not None and not callable(callback):
                raise TypeError(f"{name} must be callable")
        self.create_view = create_view
        self.bind_view = bind_view
        self.is_clickable = is_clickable
        self.is_shadow = is_shadow
        self.create_item = create_item
        self.on_click = on_click
        self.on_long_click = on_long_click
        self.attached_view = attached_view
        self.equals = equals
        self.content_equals = content_equals
        self.instance = _FactoryInstance(self)
        self._released = False

    def __call__(self, *factory_args, **row_options):
        if self._released:
            raise RuntimeError("SimpleSettingFactory has been released")
        return Custom(factory=self.instance.java, factory_args=factory_args,
            **row_options)

    def release(self):
        self._released = True

    def _desktop_build(self, plugin, setting):
        if self._released:
            raise RuntimeError("SimpleSettingFactory has been released")
        from client_utils import get_selected_account
        try:
            account = get_selected_account()
        except RuntimeError:
            account = 0
        from android_telegram import DesktopFragment
        fragment = DesktopFragment.getInstance(account)
        context = fragment.getParentActivity() if fragment is not None else None
        item = (self.create_item(plugin, setting, setting.factory_args)
            if self.create_item else None)
        if item is None:
            from android_telegram import _DesktopUItem
            item = _DesktopUItem("custom")
        view = self.create_view(context, None, account, 0, None)
        if not callable(getattr(view, "serialize", None)):
            raise TypeError("SimpleSettingFactory.create_view must return an Android View")
        self.bind_view(view, item, False, None, None)
        if self.attached_view:
            self.attached_view(None, view, item)
        return view, item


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
        if row.factory is not None:
            result["custom_kind"] = "factory"
            row_clickable = getattr(row.factory, "is_clickable", None)
            if row_clickable is None:
                row_clickable = callable(getattr(row.factory, "onClick", None))
            result["factory_clickable"] = bool(row_clickable)
            result["factory_shadow"] = bool(
                getattr(row.factory, "is_shadow", False))
            result["factory_has_on_click"] = callable(
                getattr(row.factory, "on_click", None)
                or getattr(row.factory, "onClick", None))
        elif row.view is not None:
            result["custom_kind"] = "view"
        elif row.item is not None:
            result["custom_kind"] = "item"
            to_dict = getattr(row.item, "to_dict", None)
            if callable(to_dict):
                result["item"] = to_dict()
    return result
