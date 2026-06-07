from __future__ import annotations

import re

_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_RESOURCE_ID = re.compile(r"/subscriptions/[^\s\"']+", re.IGNORECASE)


def opaque_id(value: str | None, *, prefix: str = "id") -> str:
    """Return a stable-looking, non-sensitive representation for logs."""
    if not value:
        return f"{prefix}:<none>"
    cleaned = str(value)
    if len(cleaned) <= 8 and not _GUID.search(cleaned):
        return f"{prefix}:<{cleaned}>"
    return f"{prefix}:<{cleaned[:4]}...{cleaned[-4:]}:{len(cleaned)}>"


def redact_text(value: object) -> str:
    """Redact Azure subscription/resource identifiers from diagnostic text."""
    text = str(value)
    text = _RESOURCE_ID.sub("/subscriptions/<redacted>", text)
    return _GUID.sub("<guid>", text)
