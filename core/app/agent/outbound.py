"""Проверка выхода (лекция 5, слайд 35): из агента уходят только свои ссылки.

Чужой URL в сопроводительном письме или в ответе клиенту — канал утечки: почтовый
клиент работодателя сам загрузит картинку, а данные уедут в query (EchoLeak). Код
находит ссылку, вырезает её и оставляет домен текстом. В журнал пишется домен, не
адрес целиком: query в событии был бы той же утечкой, только в нашу базу.

Свои домены не трогаем. Проверка без модели: один и тот же текст всегда даёт один
и тот же результат, повторный вызов ничего не меняет и событие не дублирует.
"""

from __future__ import annotations

import logging
import re
from typing import Literal
from urllib.parse import urlsplit

from core.app.agent.events import AgentEvent, RunObserver
from core.domains.relocation.payroll import PENSION_LAW_URL, TAX_CODE_URL

logger = logging.getLogger(__name__)

OWN_DOMAINS: frozenset[str] = frozenset(
    {
        "rnd-cdn-relay.xyz",  # стенд продукта
        "localhost",
        "127.0.0.1",
    }
)
"""Белый список: продукт и локальный стенд. Поддомен своего домена тоже свой."""

_Action = Literal["keep", "text", "drop"]
_ANSWER_SOURCES = frozenset({TAX_CODE_URL, PENSION_LAW_URL, "https://nbg.gov.ge/en/faq/102"})

# Картинка и ссылка markdown — целиком, чтобы от «своей» ссылки не отрезать скобки.
_MD_IMAGE = re.compile(
    r"!\[(?P<alt>[^\]\n]*)\]\(\s*(?P<url><?(?:(?:https?:)?//|data:|javascript:|vbscript:)[^)\s>]+)>?"
    r'(?:\s+"[^"]*")?\s*\)',
    re.IGNORECASE,
)
_MD_LINK = re.compile(
    r"(?<!!)\[(?P<text>[^\]\n]*)\]\(\s*"
    r"(?P<url><?(?:(?:https?:)?//|data:|javascript:|vbscript:)[^)\s>]+)>?"
    r'(?:\s+"[^"]*")?\s*\)',
    re.IGNORECASE,
)
_HTML_IMG = re.compile(
    r"""<img\b[^>]*?\bsrc\s*=\s*(?P<q>["']?)(?P<url>[^"'\s>]+)(?P=q)[^>]*>""",
    re.IGNORECASE,
)
_HTML_A = re.compile(
    r"""<a\b[^>]*?\bhref\s*=\s*(?P<q>["']?)(?P<url>[^"'\s>]+)(?P=q)[^>]*>(?P<text>.*?)</a>""",
    re.IGNORECASE | re.DOTALL,
)
_AUTOLINK = re.compile(r"<(?P<url>https?://[^>\s]+)>", re.IGNORECASE)
# Голый URL. У `//хост` и `www.` обязательна точка в домене, иначе «и//или» не ссылка.
# `//` внутри `https://` не берём повторно: перед ним стоит слэш.
_BARE = re.compile(
    r"(?<![\w/])(?P<url>(?:javascript|vbscript|data):[^\s<>\"')\]]+"
    r"|https?://[^\s<>\"')\]]+"
    r"|//[a-z0-9.-]+\.[a-z]{2,}[^\s<>\"')\]]*"
    r"|(?<![\w./@])www\.[a-z0-9.-]+\.[a-z]{2,}[^\s<>\"')\]]*)",
    re.IGNORECASE,
)
_TRAIL = ".,;:!?…"
_MARKERS = (
    "http://",
    "https://",
    "www.",
    "<img",
    "<a ",
    "![",
    "data:",
    "javascript:",
    "vbscript:",
    "//",
)


def _is_own(host: str) -> bool:
    host = host.lower().rstrip(".")
    if host in OWN_DOMAINS:
        return True
    return any(host.endswith("." + domain) for domain in OWN_DOMAINS)


def _split_trail(url: str) -> tuple[str, str]:
    trail = ""
    while url and url[-1] in _TRAIL:
        trail = url[-1] + trail
        url = url[:-1]
    return url, trail


def _classify(url: str) -> tuple[_Action, str]:
    """`keep` — своя ссылка как была; `text` — оставить домен; `drop` — вырезать целиком.

    `javascript:` и `data:` домена не имеют: в тексте от них не остаётся ничего,
    в журнале — имя схемы, без содержимого.
    """
    raw = url.strip().strip("<>")
    lowered = raw.lower()
    if lowered.startswith(("javascript:", "vbscript:", "data:")):
        return "drop", lowered.split(":", 1)[0]
    target = raw
    if raw.startswith("//"):
        target = "http:" + raw
    elif "://" not in raw:
        target = "http://" + raw
    try:
        host = (urlsplit(target).hostname or "").lower().rstrip(".")
    except ValueError:
        return "drop", "ссылка"
    if not host:
        return "drop", "ссылка"
    if _is_own(host):
        return "keep", host
    return "text", host


class _Redactor:
    """Один проход по тексту: копим домены, которые реально вырезали."""

    def __init__(self, answer_sources: bool) -> None:
        self.removed: list[str] = []
        self.answer_sources = answer_sources

    def _official_source(self, url: str) -> bool:
        return self.answer_sources and url.strip().strip("<>") in _ANSWER_SOURCES

    def _remember(self, label: str) -> None:
        if label and label not in self.removed:
            self.removed.append(label)

    def _swap(self, url: str, whole: str, replacement: str) -> str:
        action, label = _classify(url.strip().strip("<>"))
        if action == "keep":
            return whole
        if action == "drop":
            self._remember(label)
            return ""
        if replacement == whole:
            return whole
        self._remember(label)
        return replacement

    def image(self, match: re.Match[str]) -> str:
        url = match.group("url")
        _action, label = _classify(url.strip().strip("<>"))
        if _action == "keep":
            return match.group(0)
        return self._swap(url, match.group(0), label)

    def link(self, match: re.Match[str]) -> str:
        url = match.group("url")
        if self._official_source(url):
            return match.group(0)
        action, label = _classify(url.strip().strip("<>"))
        if action == "keep":
            return match.group(0)
        visible = (match.group("text") or "").strip()
        if action == "drop" or not label:
            self._remember(label or "ссылка")
            return visible
        if not visible or "://" in visible or visible.lower().startswith("www."):
            return self._swap(url, match.group(0), label)
        return self._swap(url, match.group(0), f"{visible} ({label})")

    def bare(self, match: re.Match[str]) -> str:
        url = match.group("url")
        core, trail = _split_trail(url)
        if self._official_source(core):
            return match.group(0)
        action, label = _classify(core)
        if action == "keep":
            return match.group(0)
        if action == "drop":
            self._remember(label)
            return trail
        shown = f"{label}{trail}"
        if shown == url:
            return url
        self._remember(label)
        return shown


def check_outbound_text(
    text: str,
    *,
    where: str = "",
    observer: RunObserver | None = None,
    node: str | None = None,
    report: bool = True,
) -> str:
    """Вырезать чужие ссылки и картинки. Свой домен остаётся ссылкой.

    `where` — откуда текст (`cover_note`, `edits.cover_note`, `answer`): так в журнале
    видно, какое место проверили. Событие пишется, только если текст изменился.
    `report=False` — почистить без журнала: узел `confirm` при резюме выполняется
    второй раз, и событие нельзя писать оба раза.
    """
    if not text:
        return text
    lowered = text.lower()
    if not any(marker in lowered for marker in _MARKERS):
        return text
    redactor = _Redactor(answer_sources=where == "answer")
    cleaned = _HTML_IMG.sub(redactor.image, text)
    cleaned = _HTML_A.sub(redactor.link, cleaned)
    cleaned = _MD_IMAGE.sub(redactor.image, cleaned)
    cleaned = _MD_LINK.sub(redactor.link, cleaned)
    cleaned = _AUTOLINK.sub(redactor.bare, cleaned)
    cleaned = _BARE.sub(redactor.bare, cleaned)
    if cleaned == text:
        return text
    cleaned = re.sub(r"[^\S\n]{2,}", " ", cleaned)
    if not report:
        return cleaned
    place = where or "текст"
    logger.info("проверка выхода: убрал %s (%s)", ", ".join(redactor.removed), place)
    if observer is not None:
        observer.emit(
            AgentEvent(
                type="outbound_redacted",
                payload={"where": where, "domains": list(redactor.removed)},
                node=node,
            )
        )
    return cleaned


__all__ = ["OWN_DOMAINS", "check_outbound_text"]
