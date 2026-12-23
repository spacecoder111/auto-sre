"""Unified Git diff sanitization and safety validation utilities."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Tuple

_FENCE_RE = re.compile(r"^\s*```(?:diff|patch)?\s*\n(.*?)\n```\s*$", re.DOTALL | re.IGNORECASE)
_DIFF_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.MULTILINE)
_PLUS_FILE_RE = re.compile(r"^\+\+\+ (?:b/)?(.+?)$", re.MULTILINE)
_MINUS_FILE_RE = re.compile(r"^--- (?:a/)?(.+?)$", re.MULTILINE)
_HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", re.MULTILINE)


def strip_markdown_fences(diff_text: str) -> str:
    """Remove accidental markdown code fences emitted around a unified diff."""
    if not diff_text:
        return ""
    cleaned = diff_text.lstrip().rstrip("\r\n")
    match = _FENCE_RE.match(cleaned)
    if match:
        cleaned = match.group(1).strip("\r\n")
    return cleaned + ("\n" if cleaned else "")


def _is_safe_relative_path(path_str: str) -> bool:
    candidate = path_str.strip()
    if candidate in ("/dev/null", "dev/null"):
        return True
    if candidate.startswith("/") or candidate.startswith("\\"):
        return False
    # Reject Windows drive letters (e.g. C:/foo)
    if re.match(r"^[A-Za-z]:", candidate):
        return False
    posix = PurePosixPath(candidate.replace("\\", "/"))
    if posix.is_absolute() or ".." in posix.parts:
        return False
    return True


def validate_unified_diff(diff_text: str, allow_empty: bool = False) -> Tuple[bool, str, str]:
    """Sanitize and validate a unified git diff.

    Returns (is_valid, sanitized_diff, error_message).
    """
    sanitized = strip_markdown_fences(diff_text)
    if not sanitized.strip():
        if allow_empty:
            return True, "", ""
        return False, "", "Unified diff is empty."

    if not _HUNK_HEADER_RE.search(sanitized):
        return False, sanitized, "Diff is missing valid unified hunk headers ('@@ -l,s +l,s @@')."

    referenced_paths: list[str] = []
    for m in _DIFF_HEADER_RE.finditer(sanitized):
        referenced_paths.extend([m.group(1), m.group(2)])
    for m in _MINUS_FILE_RE.finditer(sanitized):
        referenced_paths.append(m.group(1))
    for m in _PLUS_FILE_RE.finditer(sanitized):
        referenced_paths.append(m.group(1))

    if not referenced_paths:
        return False, sanitized, "Diff is missing file headers ('--- a/...' and '+++ b/...')."

    for p in referenced_paths:
        if not _is_safe_relative_path(p):
            return False, sanitized, f"Unsafe or absolute path detected in diff: {p!r}"

    return True, sanitized, ""


def extract_modified_files(diff_text: str) -> list[str]:
    """Extract sorted unique target file paths modified or created by a unified diff."""
    sanitized = strip_markdown_fences(diff_text)
    files: set[str] = set()
    for m in _PLUS_FILE_RE.finditer(sanitized):
        path = m.group(1).strip()
        if path != "/dev/null":
            files.add(path)
    if not files:
        for m in _DIFF_HEADER_RE.finditer(sanitized):
            files.add(m.group(2).strip())
    return sorted(files)
