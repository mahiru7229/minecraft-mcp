"""Local security helpers: path allowlisting, safe identifiers, and token checks."""

from __future__ import annotations

import hmac
import re
from pathlib import Path

_ID_RE = re.compile(r"^[a-z0-9_][a-z0-9_\-\.]*$")


class PathAllowlistError(PermissionError):
    """Raised when a user-supplied file path escapes configured allowed roots."""


def validate_identifier(value: str, label: str = "identifier") -> str:
    raw = value.strip()
    if not raw or not _ID_RE.match(raw) or ".." in raw:
        raise ValueError(f"Invalid {label}: {value!r}")
    return raw


def resolve_allowed_path(candidate: str | Path, allowed_roots: list[Path]) -> Path:
    """Resolve candidate path and ensure it resides strictly inside one allowed root."""
    if not allowed_roots:
        raise PathAllowlistError("No allowed roots configured")
    target = Path(candidate).expanduser().resolve(strict=False)
    for root in allowed_roots:
        root_resolved = root.expanduser().resolve(strict=False)
        try:
            target.relative_to(root_resolved)
            return target
        except ValueError:
            continue
    raise PathAllowlistError(f"Path '{candidate}' is outside allowed roots")


def verify_bearer_token(header_value: str | None, expected_token: str) -> bool:
    if not header_value or not expected_token:
        return False
    prefix = "Bearer "
    if not header_value.startswith(prefix):
        return False
    provided = header_value[len(prefix) :].strip()
    return hmac.compare_digest(provided, expected_token)
