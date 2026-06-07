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
    """Redact Azure subscription/resource identifiers from diagnostic text."""
    text = str(value)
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
