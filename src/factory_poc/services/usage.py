"""Turn the CLI's usage.json (credits, tokens) and otel.jsonl (call counts) into a Usage record."""

import json
from pathlib import Path

from factory_poc.schemas.models import Usage

NANO = 1_000_000_000


def _span_counts(otel: Path) -> tuple[int, int]:
    chats = tools = 0
    if not otel.is_file():
        return 0, 0
    for line in otel.read_text(errors="replace").splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if d.get("type") != "span":
            continue
        name = str(d.get("name", ""))
        if name.startswith("chat "):
            chats += 1
        elif name.startswith("execute_tool"):
            tools += 1
    return chats, tools


def parse_usage(run_dir: Path, usd_per_credit: float) -> Usage | None:
    path = run_dir / "usage.json"
    if not path.is_file():
        return None
    u = json.loads(path.read_text())
    details = u.get("tokenDetails", {})

    def tok(kind: str) -> int:
        return int(details.get(kind, {}).get("tokenCount", 0))

    input_total = sum(
        int(m.get("usage", {}).get("inputTokens", 0)) for m in u.get("modelMetrics", {}).values()
    )
    reasoning = sum(
        int(m.get("usage", {}).get("reasoningTokens", 0)) for m in u.get("modelMetrics", {}).values()
    )
    credits = float(u.get("totalNanoAiu", 0)) / NANO
    chats, tools = _span_counts(run_dir / "otel.jsonl")
    changes = u.get("codeChanges", {})
    return Usage(
        ai_credits=round(credits, 4),
        usd_estimate=round(credits * usd_per_credit, 4),
        input_total=input_total,
        cache_read=tok("cache_read"),
        cache_write=tok("cache_write"),
        output=tok("output"),
        reasoning=reasoning,
        model_calls=chats,
        tool_calls=tools,
        lines_added=int(changes.get("linesAdded", 0)),
        lines_removed=int(changes.get("linesRemoved", 0)),
    )
