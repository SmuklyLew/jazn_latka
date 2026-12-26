"""Distinguish review IDs and Unicode metadata from SYSTEM package tokens."""
from __future__ import annotations

import re

_REVIEW_RANGE = re.compile(r"[0-9]+_[0-9]+_20[0-9]{6}")
_REVIEW_PREFIX = re.compile(r"(?<!\w)cp[0-9]+_[a-z][0-9]+_review_$")
_UNICODE_KEY = re.compile(r'"unicode"\s*:\s*"$')
_UNICODE_VALUE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")


def metadata_number(path: str, line: str, match: re.Match[str]) -> bool:
    """Classify just the matched token, leaving other matches on the line intact."""
    start, end = match.span()
    token = match.group()
    if (_REVIEW_RANGE.fullmatch(token) and _REVIEW_PREFIX.search(line[:start])
            and (end == len(line) or not (line[end].isalnum() or line[end] == "_"))):
        return True
    return (path.endswith("/EVIDENCE_MANIFEST.json") and _UNICODE_VALUE.fullmatch(token) is not None
            and line[end:end + 1] == '"' and _UNICODE_KEY.search(line[:start]) is not None)
