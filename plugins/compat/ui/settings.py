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


def describe(row: Any) -> dict:
    if not isinstance(row, (Header, Divider, Text, Input, Switch, Selector)):
        raise TypeError(f"Unsupported plugin settings row: {type(row).__name__}")
    return {name: value for name, value in vars(row).items() if not callable(value)} | {"type": row.type}
