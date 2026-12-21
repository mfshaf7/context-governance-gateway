"""Read-time checks for derived records created under earlier redaction rules."""

from ..normalization.normalize import normalize_text
from ..redaction.detectors import redact_text


class UnsafeDerivedContext(ValueError):
    """A saved result needs a new projection before it may be returned."""


def needs_redaction(value: object) -> bool:
    # Scan individual values, not serialized JSON. JSON escaping can hide a
    # quote boundary. Stable redaction markers remain safe to read.
    if isinstance(value, str):
        text = normalize_text(value)
        return redact_text(text)[0] != text
    if isinstance(value, dict):
        return any(needs_redaction(item) for item in value.values())
    if isinstance(value, list):
        return any(needs_redaction(item) for item in value)
    return False


def checked_record(record: dict[str, object]) -> dict[str, object]:
    if needs_redaction(record):
        raise UnsafeDerivedContext("Stored context needs a fresh projection before it can be read.")
    return record
