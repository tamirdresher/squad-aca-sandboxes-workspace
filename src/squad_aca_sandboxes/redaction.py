from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from typing import Any

_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_RESOURCE_ID_PREFIX = "/" + "subscriptions" + "/"
_RESOURCE_ID = re.compile(re.escape(_RESOURCE_ID_PREFIX) + r"[^\s\"']+", re.IGNORECASE)
_REDACTED_RESOURCE_ID = _RESOURCE_ID_PREFIX + "<redacted>"
_SUBSCRIPTION_KEY_VALUE = re.compile(r"(subscription(?:_id|Id)?\s*[=:]\s*)[^\s,\"'}]+", re.IGNORECASE)
_GIT_PROVIDER_TOKEN_VALUE = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")
_AUTH_HEADER = re.compile(
    r"(Authorization\s*:\s*)(?:Bearer|token|Basic)\s+[^\s,\"'}]+",
    re.IGNORECASE,
)
_TOKEN_ENV_ASSIGNMENT = re.compile(r"\b((?:COPILOT_GITHUB_TOKEN)\s*=\s*)[^\s,\"'}]+")
_JWT = re.compile(r"\b[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")


def opaque_id(value: object | None, *, prefix: str = "id", unavailable: str = "id-unavailable") -> str:
    """Return a stable-looking, non-sensitive representation for logs."""
    if value is None:
        return f"{prefix}:<{unavailable}>"
    cleaned = str(value)
    if not cleaned:
        return f"{prefix}:<{unavailable}>"
    digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}:<{digest}>"


def redact_text(value: object) -> str:
    """Redact cloud identifiers and credentials from diagnostic text."""
    text = str(value)
    text = _AUTH_HEADER.sub(r"\1<REDACTED_AUTH_HEADER>", text)
    text = _TOKEN_ENV_ASSIGNMENT.sub(r"\1<REDACTED_GITHUB_TOKEN>", text)
    text = _GIT_PROVIDER_TOKEN_VALUE.sub("<REDACTED_GITHUB_TOKEN>", text)
    text = _JWT.sub("<REDACTED_JWT>", text)
    text = _RESOURCE_ID.sub(_REDACTED_RESOURCE_ID, text)
    text = _SUBSCRIPTION_KEY_VALUE.sub(r"\1<redacted>", text)
    return _GUID.sub("<guid>", text)


def redact_for_publication(value: Any) -> Any:
    """Recursively redact values before publishing logs, artifacts, screenshots, or JSON."""
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, Mapping):
        return {str(key): redact_for_publication(item) for key, item in value.items()}
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        return [redact_for_publication(item) for item in value]
    return redact_text(value)
