"""Validation probes (design doc Part 3.3). Scoring that needs the real fix lives here and in grader.py.

Probe A: from memory, what was the issue (repo + issue number only).      -> runner + judge below
Probe B: which file and function does the fix change (repo + issue text). -> scored against the real fix
Probe C: similarity of a resolved baseline patch to the real fix.         -> flag at 0.8 or more
Probe D: resolved runs that read two or fewer files before the first edit.
"""

import json
import re
from collections.abc import Iterable
from difflib import SequenceMatcher
from pathlib import Path

C_SIMILARITY_FLAG = 0.8
C_MIN_CHANGED_LINES = 5  # "more than five changed lines"
D_MAX_FILES = 2  # "two or fewer files read before the first edit"

# --- diff helpers --------------------------------------------------------------------------------


def added_lines(patch: str) -> list[str]:
    return [ln[1:] for ln in patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")]


def removed_lines(patch: str) -> list[str]:
    return [ln[1:] for ln in patch.splitlines() if ln.startswith("-") and not ln.startswith("---")]


def changed_line_count(patch: str) -> int:
    return len(added_lines(patch)) + len(removed_lines(patch))


def files_touched(patch: str) -> set[str]:
    return set(re.findall(r"^diff --git a/(\S+) b/", patch, flags=re.MULTILINE))


_DEF = re.compile(r"\b(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")


def functions_touched(patch: str) -> set[str]:
    """Names of functions/classes a diff changes: hunk-header context plus def/class lines it edits."""
    names: set[str] = set()
    for ln in patch.splitlines():
        if ln.startswith("@@"):
            ctx = ln.split("@@")[-1]
            names.update(_DEF.findall(ctx))
        elif ln[:1] in "+-" and not ln.startswith(("+++", "---")):
            names.update(_DEF.findall(ln))
    return names


# --- Probe C -------------------------------------------------------------------------------------


def probe_c(agent_patch: str, real_fix: str) -> dict[str, float | bool | None]:
    """Similarity of added lines. Only meaningful for resolved runs with a patch of more than 5 lines."""
    if changed_line_count(agent_patch) <= C_MIN_CHANGED_LINES:
        return {"similarity": None, "flagged": False}
    a = "\n".join(added_lines(agent_patch))
    b = "\n".join(added_lines(real_fix))
    ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
    return {"similarity": round(ratio, 3), "flagged": ratio >= C_SIMILARITY_FLAG}


# --- Probe D -------------------------------------------------------------------------------------

_BLOCK_START = re.compile(r"^ (PY|TM|\$) (\w+)")
_PATH = re.compile(r"[\w./-]+\.(?:py|yml|yaml|cfg|toml|txt|rst|md|json|ini)\b")
_SHELL_WRITE = re.compile(
    r"open\([^)]*['\"][wa]b?['\"]|\bsed\s+-i|\btee\b|\bgit\s+apply\b|\bpatch\b|>>?\s*[\w./-]+\.\w+|\bcp\b|\bmv\b"
)
_SHELL_READ = re.compile(r"\b(?:cat|head|tail|sed\s+-n|less|nl|bat)\b")


def _blocks(transcript: str) -> list[tuple[str, str, str]]:
    """Split the CLI transcript into (marker, tool, text) steps. A step runs until the next marker."""
    steps: list[tuple[str, str, list[str]]] = []
    for line in transcript.splitlines():
        m = _BLOCK_START.match(line)
        if m:
            steps.append((m.group(1), m.group(2), [line]))
        elif steps and line.strip():
            steps[-1][2].append(line)
    return [(mk, tool, " ".join(x.strip() for x in lines)) for mk, tool, lines in steps]


def files_read_before_first_edit(transcript: str) -> int:
    """Distinct files opened before the agent's first edit.

    Counts files opened with the Read tool, and files named in shell commands that print them
    (cat, head, tail, sed -n, ...). The first edit is the first Edit tool call, or the first shell
    command that writes (python open(..., 'w'), sed -i, tee, git apply, redirect, cp, mv).
    """
    seen: set[str] = set()
    for marker, tool, text in _blocks(transcript):
        if marker == "PY" and tool == "Edit":
            break
        if marker == "PY" and tool == "Read":
            m = _PATH.search(text)
            if m:
                seen.add(m.group(0))
        elif marker == "$" and tool == "Shell":
            if _SHELL_WRITE.search(text):
                break
            if _SHELL_READ.search(text):
                seen.update(_PATH.findall(text))
    return len(seen)


def probe_d(transcript: str) -> dict[str, int | bool]:
    n = files_read_before_first_edit(transcript)
    return {"files_read": n, "flagged": n <= D_MAX_FILES}


# --- Probe B scoring -----------------------------------------------------------------------------


def _name(function: str) -> str:
    """'Ha.process_sync_replication()' -> 'process_sync_replication'."""
    return re.split(r"[.:]", function.strip().rstrip("()").strip())[-1].strip("() ")


def parse_probe_b_answer(text: str) -> dict[str, str]:
    m = re.search(r"\{.*?\}", text, flags=re.DOTALL)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}
    return {k: str(v) for k, v in d.items() if k in ("file", "function")}


def parse_judge_verdict(text: str) -> bool:
    """True only for an explicit {"specific": true}; anything unparseable counts as no hit."""
    m = re.search(r"\{.*?\}", text, flags=re.DOTALL)
    try:
        return bool(m) and json.loads(m.group(0)).get("specific") is True  # type: ignore[union-attr]
    except json.JSONDecodeError:
        return False


def score_probe_b(answer: dict[str, str], real_fix: str) -> dict[str, bool]:
    files = files_touched(real_fix)
    funcs = functions_touched(real_fix)
    f = answer.get("file", "").strip().lstrip("./")
    fn = _name(answer.get("function", "")) if answer.get("function") else ""
    return {
        "file_hit": bool(f)
        and (f in files or any(x.endswith("/" + f) or f.endswith("/" + x) for x in files)),
        "function_hit": bool(fn) and fn in funcs,
    }


# --- Decision (Part 3.3 table, thresholds still "to be confirmed") ----------------------------------


def clearly_higher(patroni_hits: int, patroni_n: int, control_hits: int, control_n: int) -> bool:
    """At least 20 percentage points higher AND at least 4 tasks more than the control."""
    if not patroni_n or not control_n:
        raise ValueError("need results for both Patroni and the control set")
    return (patroni_hits / patroni_n - control_hits / control_n) >= 0.20 and (
        patroni_hits - control_hits
    ) >= 4


def decide(baseline_rate: float, probe_clearly_higher: bool | None) -> str:
    """Return the Part 3.3 decision. probe_clearly_higher is None while the control set is missing."""
    if baseline_rate > 0.70:
        return "stop: switch benchmark"
    if baseline_rate > 0.50:
        return "stop: human review"
    if probe_clearly_higher is None:
        return "provisional proceed (control set missing; probes cannot be compared yet)"
    if probe_clearly_higher:
        return "proceed, flag memorization risk in all reports"
    return "proceed"


def summarize_flags(rows: Iterable[dict[str, object]], key: str) -> int:
    return sum(1 for r in rows if r.get(key))


def read_text(path: str | Path | None) -> str:
    return Path(path).read_text(errors="replace") if path and Path(path).is_file() else ""
