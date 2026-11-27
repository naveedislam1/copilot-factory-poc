"""The leak guard: nothing that names or copies a benchmark task may enter the kit.

A proposed lesson is rejected if its text:
  1. names a benchmark task (its id, such as patroni__patroni-3310, or the short form patroni-3310),
  2. refers to a benchmark issue or pull request number (#1234, issues/1234, pull/1234),
  3. contains the name of a hidden test (the tests that must fail before and pass after the fix),
  4. contains 30 or more characters copied from a real fix or from its tests.

The guard reads the answer key to compare, and only ever reports the rule that fired, never the matching
text, so a failed lesson cannot teach the improver what the answer was. It checks every task, not only the
tasks a lesson came from.
"""

import ast
import json
import re
from dataclasses import dataclass, field
from typing import Any

from factory_poc.config import Settings
from factory_poc.services import dataset

COPY_CHARS = 30
MIN_TEST_NAME = 8


@dataclass
class GuardResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)


def _norm(text: str) -> str:
    return " ".join(text.split())


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str) and value.strip():
        for parse in (json.loads, ast.literal_eval):
            try:
                parsed = parse(value)
            except (ValueError, SyntaxError):
                continue
            if isinstance(parsed, list):
                return [str(v) for v in parsed]
        return [value]
    return []


def _numbers(*values: Any) -> set[str]:
    return {m for v in values for m in re.findall(r"\d{3,6}", str(v))}


def _added_lines(patch: str) -> list[str]:
    return [ln[1:] for ln in patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")]


def _grams(text: str, n: int = COPY_CHARS) -> set[str]:
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def _test_function(test_id: str) -> str:
    return re.sub(r"\[.*\]$", "", test_id.split("::")[-1]).strip()


def check(settings: Settings, text: str) -> GuardResult:
    """Run all four rules over `text` against every benchmark task. Returns the rules that fired."""
    norm = _norm(text)
    grams = _grams(norm)
    fired: list[str] = []

    def hit(reason: str) -> None:
        if reason not in fired:
            fired.append(reason)

    for task_id in dataset.list_task_ids(settings):
        key = dataset.read_answer_key(settings, task_id)
        short = task_id.split("__")[-1]
        if task_id in text or re.search(rf"(?<![\w-]){re.escape(short)}(?![\w])", text, re.IGNORECASE):
            hit("names a benchmark task")
        for n in _numbers(key.get("issue_numbers", ""), key.get("pull_number", "")):
            if re.search(rf"(?:#|issues?/|pulls?/)\s*{n}\b", text, re.IGNORECASE):
                hit("refers to a benchmark issue or pull request number")
        for test_id in _as_list(key.get("FAIL_TO_PASS", [])):
            fn = _test_function(test_id)
            if test_id in text or (len(fn) >= MIN_TEST_NAME and re.search(rf"\b{re.escape(fn)}\b", text)):
                hit("contains the name of a hidden test")
        for patch_field in ("patch", "test_patch"):
            for line in _added_lines(str(key.get(patch_field, ""))):
                line = _norm(line)
                if len(line) >= COPY_CHARS and grams & _grams(line):
                    hit("contains 30 or more characters copied from a real fix")
    return GuardResult(ok=not fired, reasons=fired)
