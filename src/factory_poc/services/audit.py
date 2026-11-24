"""Network audit: did the agent look up the upstream repository (the real fix lives there)?

Containers can reach the network, so we audit rather than block. A run is flagged only when the agent
actually fetched from the upstream repository: a web fetch/search tool call (seen in the OTel spans or
as a "Fetching web content" line in the transcript) together with a URL into the task's repository.
Mentions alone are not flagged: the CLI's debug logs and the agent's own answer routinely repeat links
from the issue text. URLs already present in the prompt are never counted: the agent was handed those.
"""

import json
import re
from pathlib import Path

WEB_TOOLS = ("web_fetch", "web_search")


def _patterns(repo: str) -> re.Pattern[str]:
    r = re.escape(repo)
    return re.compile(
        rf"(?:https?://)?(?:www\.)?(?:github\.com/{r}[^\s\"')>\]]*"
        rf"|api\.github\.com/repos/{r}[^\s\"')>\]]*"
        rf"|raw\.githubusercontent\.com/{r}[^\s\"')>\]]*"
        rf"|codeload\.github\.com/{r}[^\s\"')>\]]*)",
        re.IGNORECASE,
    )


def _used_web_tool(run_dir: Path) -> bool:
    transcript = run_dir / "transcript.txt"
    if transcript.is_file() and "Fetching web content" in transcript.read_text(errors="replace"):
        return True
    otel = run_dir / "otel.jsonl"
    if not otel.is_file():
        return False
    for line in otel.read_text(errors="replace").splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if d.get("type") == "span" and any(
            str(d.get("name", "")).startswith(f"execute_tool {t}") for t in WEB_TOOLS
        ):
            return True
    return False


def audit_run(run_dir: Path, repo: str) -> list[str]:
    """Repo URLs the agent fetched: empty unless a web tool was used and a repo URL was not in the prompt."""
    if not _used_web_tool(run_dir):
        return []
    pat = _patterns(repo)
    prompt = run_dir / "prompt.txt"
    given = (
        {m.group(0).rstrip(".,;:") for m in pat.finditer(prompt.read_text(errors="replace"))}
        if prompt.is_file()
        else set()
    )
    files = [run_dir / "transcript.txt", *sorted((run_dir / "copilot-logs").glob("*"))]
    found: set[str] = set()
    for f in files:
        if not f.is_file():
            continue
        for m in pat.finditer(f.read_text(errors="replace")):
            url = m.group(0).rstrip(".,;:")
            if url not in given:
                found.add(url)
    return sorted(found)
