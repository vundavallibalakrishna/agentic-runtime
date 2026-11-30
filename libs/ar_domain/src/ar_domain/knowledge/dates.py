"""When a knowledge document was written, from the document's own standard metadata.

A passage was shown with its title and address only, so a 2015 announcement or a job
title from a 2018 article read as current, and the assistant stated them as today's
facts. A document's dates now come from what it says about itself:

- a web page: schema.org ``datePublished`` / ``dateModified`` (JSON-LD), then the Open
  Graph ``article:published_time`` / ``article:modified_time``, then the first
  ``<time datetime>``;
- a Word file: its core properties (``dcterms:created`` / ``dcterms:modified``);
- a PDF: its information dictionary (``/CreationDate`` / ``/ModDate``).

The date a sitemap gave (kept as the document's version hint) is the modified date of a
page that names none. Nothing is guessed from the text. Spec: docs/03-specs/10-knowledge.md.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import orjson

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

_JSON_LD = re.compile(
    r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL
)
_META = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')
_TIME = re.compile(r"<time\b[^>]*\bdatetime\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
_PDF_DATE = re.compile(rb"/(CreationDate|ModDate)\s*\(D:(\d{4})(\d{2})?(\d{2})?")
_CORE = re.compile(r"<dcterms:(created|modified)[^>]*>([^<]+)</dcterms:\1>")
# Types whose dates are the document's own. A page's WebSite or Organization node is not.
_DATED_TYPES = ("Article", "BlogPosting", "NewsArticle", "Report", "WebPage", "CreativeWork")
_WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def document_dates(raw: bytes, mime_type: str) -> dict[str, str]:
    """``published_at`` and ``modified_at`` as ISO dates, each only when the document says."""
    mime = (mime_type or "").lower()
    try:
        if "html" in mime or raw[:512].lstrip().lower().startswith((b"<!doctype html", b"<html")):
            found = _html_dates(raw.decode("utf-8", errors="replace"))
        elif mime == _WORD:
            found = _word_dates(raw)
        elif mime == "application/pdf" or raw[:5] == b"%PDF-":
            found = _pdf_dates(raw)
        else:
            found = {}
    except ValueError, KeyError, zipfile.BadZipFile:
        found = {}
    return {key: value for key, value in found.items() if value}


def note_dates(document: dict[str, object], raw: bytes) -> None:
    """Keep the document's dates on it: in ``metadata`` and as ``source_modified_at``."""
    found = document_dates(raw, str(document.get("mime_type") or ""))
    if "modified_at" not in found:
        hinted = _iso(str(document.get("version_hint") or ""))
        if hinted:
            found["modified_at"] = hinted
    metadata = document.get("metadata")
    kept: dict[str, object] = dict(metadata) if isinstance(metadata, dict) else {}
    for key in ("published_at", "modified_at"):
        if key in found:
            kept[key] = found[key]
        else:
            kept.pop(key, None)
    document["metadata"] = kept
    when = found.get("modified_at") or found.get("published_at")
    document["source_modified_at"] = (
        datetime.fromisoformat(when).replace(tzinfo=UTC) if when else None
    )


def date_note(hit: Mapping[str, object]) -> str:
    """`` · published 3 July 2018`` for a passage whose document says when, else ""."""
    published = _iso(str(hit.get("published_at") or ""))
    if published:
        return f" · published {_spoken(published)}"
    modified = _iso(str(hit.get("modified_at") or ""))
    return f" · updated {_spoken(modified)}" if modified else ""


def hit_dates(document: dict[str, object]) -> dict[str, str]:
    """The dates a search hit carries for its document."""
    metadata = document.get("metadata")
    kept = metadata if isinstance(metadata, dict) else {}
    return {
        key: str(kept[key])
        for key in ("published_at", "modified_at")
        if _iso(str(kept.get(key) or ""))
    }


def _html_dates(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for block in _JSON_LD.findall(text):
        for node in _nodes(block):
            kind = node.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if not any(str(item) in _DATED_TYPES for item in kinds):
                continue
            found.setdefault("published_at", _iso(str(node.get("datePublished") or "")))
            found.setdefault("modified_at", _iso(str(node.get("dateModified") or "")))
    found = {key: value for key, value in found.items() if value}
    for tag in _META.findall(text):
        attrs = {name.lower(): (a or b) for name, _, a, b in _ATTR.findall(tag)}
        name = (attrs.get("property") or attrs.get("name") or "").lower()
        value = _iso(attrs.get("content", ""))
        if name == "article:published_time" and value:
            found.setdefault("published_at", value)
        elif name == "article:modified_time" and value:
            found.setdefault("modified_at", value)
    if "published_at" not in found:
        first = _TIME.search(text)
        value = _iso(first.group(1)) if first else ""
        if value:
            found["published_at"] = value
    return found


def _nodes(block: str) -> list[dict[str, Any]]:
    try:
        value = orjson.loads(block)
    except orjson.JSONDecodeError:
        return []
    items = value if isinstance(value, list) else [value]
    nodes: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        graph = item.get("@graph")
        if isinstance(graph, list):
            nodes.extend(node for node in graph if isinstance(node, dict))
        else:
            nodes.append(item)
    return nodes


def _word_dates(raw: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        core = archive.read("docProps/core.xml").decode("utf-8", errors="replace")
    found: dict[str, str] = {}
    for name, value in _CORE.findall(core):
        found["published_at" if name == "created" else "modified_at"] = _iso(value)
    return found


def _pdf_dates(raw: bytes) -> dict[str, str]:
    found: dict[str, str] = {}
    for name, year, month, day in _PDF_DATE.findall(raw[:200_000] + raw[-200_000:]):
        value = _iso(f"{year.decode()}-{(month or b'01').decode()}-{(day or b'01').decode()}")
        key = "published_at" if name == b"CreationDate" else "modified_at"
        found.setdefault(key, value)
    return found


def _iso(value: str) -> str:
    """``YYYY-MM-DD`` for a date or timestamp written in ISO form, else ""."""
    match = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", value)
    if not match:
        return ""
    try:
        day = datetime(int(match.group(1)), int(match.group(2)), int(match.group(3)), tzinfo=UTC)
    except ValueError:
        return ""
    if not 1990 <= day.year <= datetime.now(UTC).year + 1:
        return ""
    return day.date().isoformat()


def _spoken(iso: str) -> str:
    day = datetime.fromisoformat(iso)
    return f"{day.day} {day.strftime('%B')} {day.year}"
