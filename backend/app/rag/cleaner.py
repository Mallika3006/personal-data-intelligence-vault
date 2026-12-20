"""Text normalization and cleaning utilities for extracted document text."""

import re
import unicodedata

# Matches control characters other than \t (0x09) and \n (0x0A).
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Rejoins hyphenated words split across line breaks (e.g., "architec-\nture").
_SOFT_HYPHEN_BREAK_RE = re.compile(r"([A-Za-z]{2,})-\n([a-z]{2,})")
_TRAILING_SPACES_RE = re.compile(r"[ \t]+\n")
_MULTI_SPACES_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINES_RE = re.compile(r"\n{3,}")


def clean_extracted_text(raw_text: str) -> str:
    """Normalize Unicode, strip control characters, repair soft wraps, and trim whitespace."""
    if not raw_text:
        return ""

    text = unicodedata.normalize("NFKC", raw_text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHAR_RE.sub("", text)
    text = _SOFT_HYPHEN_BREAK_RE.sub(r"\1\2", text)
    text = _TRAILING_SPACES_RE.sub("\n", text)
    text = _MULTI_SPACES_RE.sub(" ", text)
    text = _MULTI_NEWLINES_RE.sub("\n\n", text)
    return text.strip()
