"""Домен relocation: база знаний по правилам стран (K-1) и QA-ассистент по ней.

Публичный API — ленивый (`__getattr__`).
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "ASSISTANTS",
    "Answer",
    "Fragment",
    "KnowledgeBase",
    "answer",
    "get_kb",
]

_LAZY: dict[str, tuple[str, str]] = {
    "ASSISTANTS": ("core.domains.relocation.qa", "ASSISTANTS"),
    "Answer": ("core.domains.relocation.qa", "Answer"),
    "Fragment": ("core.domains.relocation.chunks", "Fragment"),
    "KnowledgeBase": ("core.domains.relocation.search", "KnowledgeBase"),
    "answer": ("core.domains.relocation.qa", "answer"),
    "get_kb": ("core.domains.relocation.search", "get_kb"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr = target
    import importlib

    return getattr(importlib.import_module(mod_name), attr)
