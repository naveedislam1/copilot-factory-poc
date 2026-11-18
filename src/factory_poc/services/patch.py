"""Patch helpers. Pure functions, no I/O."""

import re

_DIFF_HEADER = re.compile(r"^diff --git a/(\S+) b/(\S+)$", re.MULTILINE)


def files_in_patch(patch: str) -> set[str]:
    return {m.group(2) for m in _DIFF_HEADER.finditer(patch)}


def split_by_file(patch: str) -> dict[str, str]:
    """Split a unified git diff into {path: diff_chunk}."""
    starts = [m.start() for m in _DIFF_HEADER.finditer(patch)]
    chunks: dict[str, str] = {}
    for i, s in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(patch)
        chunk = patch[s:end]
        m = _DIFF_HEADER.match(chunk)
        if m:
            chunks[m.group(2)] = chunk
    return chunks


def drop_files(patch: str, excluded: set[str]) -> tuple[str, str]:
    """Return (patch without excluded files, the removed part kept for analysis)."""
    kept, removed = [], []
    for path, chunk in split_by_file(patch).items():
        (removed if path in excluded else kept).append(chunk)
    return "".join(kept), "".join(removed)
