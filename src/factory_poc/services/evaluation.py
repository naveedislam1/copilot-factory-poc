# ruff: noqa: E501
"""The Evaluation Orchestrator's side of the POC: what goes into and out of the two systems, the task order,
and the results for all tasks in a standard format (an Excel workbook and a graph).

Two execution systems are treated as black boxes: Copilot (the plain baseline) and the Factory (the fixed
process, and the learning factory that keeps improving its kit). Each one gets a defined input (the task) and
returns a defined output (the run). The benchmark scores the patch; nothing from the scorer's folder (hidden
test names, assertions, logs) is part of an output.

The first result on a task is the result. A rerun never replaces it: the per-task rows below always show the
earliest counted run, and the summary says so.
"""

import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import xlsxwriter  # type: ignore[import-untyped]
from pydantic import BaseModel

from factory_poc.config import Settings
from factory_poc.schemas.models import Configuration, RunRecord
from factory_poc.services import dataset, metrics, outcome, reference
from factory_poc.services.chart import smooth_path

SETUPS = (
    (Configuration.BASELINE, "baseline", "Plain Copilot (baseline)"),
    (Configuration.FACTORY, "factory", "Factory"),
    (Configuration.LEARNING_FACTORY, "learning", "Factory that learns and updates its kit"),
)
COLORS = {"baseline": "#1f2f5f", "factory": "#e08a2c", "learning": "#22aa77"}
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NOTES = (
    "Pass rate = passes / (attempted tasks - infrastructure errors). No-patch runs and timeouts are unresolved "
    "tasks and stay in the denominator. Infrastructure errors are listed apart.",
    "Same model, same task set and comparable work limits for every setup. The Results sheet shows the first "
    "result on each task; a rerun never replaces it.",
    "The Factory score is a sequential score: the first result on each task with the kit that existed at that "
    "time. It is not the score of one final kit version. A rerun on tasks the Factory learned from is in-sample.",
)


class SystemInput(BaseModel):
    """What a system is given for one task. The same for both systems apart from the kit."""

    system: str  # copilot | factory
    task_id: str
    issue: str
    repo: str
    base_commit: str
    kit_version: str | None = None  # the Factory only


class SystemOutput(BaseModel):
    """What a system returns for one task: the run and its result, without any hidden test detail."""

    system: str
    run_id: str
    task_id: str
    status: str
    patch_path: str | None
    resolved: bool | None
    outcome: str | None
    task_status: str | None
    kit_version: str | None
    stop_reason: str | None
    credits: float | None
    minutes: float | None


def system_of(configuration: Configuration) -> str:
    return "copilot" if configuration is Configuration.BASELINE else "factory"


def system_input(
    settings: Settings, task_id: str, system: str, kit_version: str | None = None
) -> SystemInput:
    task = dataset.get_task(settings, task_id)
    return SystemInput(
        system=system,
        task_id=task_id,
        issue=task.problem_statement,
        repo=task.repo,
        base_commit=task.base_commit,
        kit_version=kit_version if system == "factory" else None,
    )


def system_output(record: RunRecord) -> SystemOutput:
    return SystemOutput(
        system=system_of(record.configuration),
        run_id=record.run_id,
        task_id=record.task_id,
        status=record.status.value,
        patch_path=record.patch_path,
        resolved=record.resolved,
        outcome=record.outcome,
        task_status=record.task_status,
        kit_version=record.kit_version,
        stop_reason=record.stop_reason,
        credits=record.usage.ai_credits if record.usage else None,
        minutes=record.minutes,
    )


def task_order(settings: Settings) -> list[str]:
    """The order in which the benchmark's tasks get executed: oldest first."""
    return [t.instance_id for t in dataset.ordered_tasks(settings)]


def first_results(settings: Settings) -> dict[tuple[str, Configuration], SystemOutput]:
    """The first counted run of each task for each setup. A later run never replaces it."""
    first: dict[tuple[str, Configuration], RunRecord] = {}
    for r in sorted(metrics._counted(settings), key=lambda r: r.run_id):
        first.setdefault((r.task_id, r.configuration), r)
    return {k: system_output(v) for k, v in first.items()}


def result_rows(settings: Settings) -> list[dict[str, Any]]:
    """One row per task, in task order, with the first result of each setup."""
    first = first_results(settings)
    development = reference.development_tasks(settings)
    rows = []
    for n, tid in enumerate(task_order(settings), start=1):
        row: dict[str, Any] = {
            "n": n,
            "task_id": tid,
            "development": tid in development,
            "approach": _approach(settings, tid),
        }
        for config, key, _ in SETUPS:
            out = first.get((tid, config))
            row[key] = None if out is None else ("passed" if out.resolved else "not passed")
            row[f"{key}_status"] = out.task_status if out else None
            row[f"{key}_outcome"] = out.outcome if out else None
            row[f"{key}_kit"] = (out.kit_version or "")[:8] if out else None
            row[f"{key}_credits"] = out.credits if out else None
        rows.append(row)
    return rows


def _approach(settings: Settings, task_id: str) -> str:
    """The recorded note when a passing patch took a different approach from the reference, else empty."""
    path = reference.reference_path(settings, task_id)
    if not path.is_file():
        return ""
    try:
        a = json.loads(path.read_text()).get("approach")
    except (OSError, ValueError):
        return ""
    return a["description"] if a and a.get("differs") else ""


def summary_rows(settings: Settings) -> list[dict[str, Any]]:
    """Per setup: attempted, passes, fixed-with-regression, other failures, no-patch or timeouts, infra errors."""
    summary = metrics.compute(settings)["summary"]
    rows = []
    for _, key, label in SETUPS:
        name = {"baseline": "baseline", "factory": "factory", "learning": "learning_factory"}[key]
        o = summary[name]["outcomes"]
        attempted = sum(o.values())
        eligible = attempted - o["infra_error"]
        rows.append(
            {
                "setup": label,
                "attempted": attempted,
                "passes": o["passed"],
                "fixed_with_regression": o["regression"],
                "other_failures": o["failed"],
                "no_patch_or_timeout": o["no_patch"] + o["timeout"],
                "infrastructure_errors": o["infra_error"],
                "pass_rate_pct": round(100 * o["passed"] / eligible, 1) if eligible else None,
                "credits": summary[name]["credits"],
            }
        )
    return rows


def curve_points(settings: Settings) -> list[dict[str, Any]]:
    return metrics.compute(settings)["curve"]  # type: ignore[no-any-return]


SUMMARY_COLUMNS = (
    ("setup", "Setup"),
    ("attempted", "Attempted tasks"),
    ("passes", "Passes"),
    ("fixed_with_regression", "Issue fixed, regression introduced"),
    ("other_failures", "Other failures"),
    ("no_patch_or_timeout", "No patch or timeout"),
    ("infrastructure_errors", "Infrastructure errors (not in the rate)"),
    ("pass_rate_pct", "Pass rate %"),
    ("credits", "AI credits"),
)


def workbook_bytes(settings: Settings) -> bytes:
    """The results workbook: Summary, Results (one row per task) and Curve (with a line chart)."""
    summary, rows, curve = summary_rows(settings), result_rows(settings), curve_points(settings)
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    head = wb.add_format(
        {"bold": True, "bg_color": "#e8ecf4", "border": 1, "text_wrap": True, "valign": "top"}
    )
    wrap = wb.add_format({"text_wrap": True, "valign": "top"})

    ws = wb.add_worksheet("Summary")
    for c, (_, title) in enumerate(SUMMARY_COLUMNS):
        ws.write(0, c, title, head)
    for r, row in enumerate(summary, start=1):
        for c, (key, _) in enumerate(SUMMARY_COLUMNS):
            ws.write(r, c, row[key])
    ws.set_column(0, 0, 34)
    ws.set_column(1, len(SUMMARY_COLUMNS) - 1, 18)
    ws.write(len(summary) + 2, 0, f"Created {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}")
    for i, note in enumerate(NOTES):
        ws.merge_range(len(summary) + 4 + i, 0, len(summary) + 4 + i, 8, note, wrap)
        ws.set_row(len(summary) + 4 + i, 32)

    ws = wb.add_worksheet("Results")
    titles = ["#", "Task", "Development data", "Different approach (review only)"]
    for _, _, label in SETUPS:
        titles += [f"{label}: result", "task status", "outcome", "kit"]
    for c, t in enumerate(titles):
        ws.write(0, c, t, head)
    for r, row in enumerate(rows, start=1):
        ws.write(r, 0, row["n"])
        ws.write(r, 1, row["task_id"])
        ws.write(r, 2, "yes" if row["development"] else "")
        ws.write(r, 3, row["approach"], wrap)
        c = 4
        for _, key, _ in SETUPS:
            ws.write(r, c, row[key])
            ws.write(r, c + 1, outcome.TASK_STATUS_LABELS.get(row[f"{key}_status"] or "", ""))
            ws.write(r, c + 2, row[f"{key}_outcome"] or "")
            ws.write(r, c + 3, row[f"{key}_kit"] or "")
            c += 4
    ws.set_column(0, 0, 4)
    ws.set_column(1, 1, 24)
    ws.set_column(2, len(titles) - 1, 20)
    ws.set_column(3, 3, 40)
    ws.freeze_panes(1, 2)
    ws.write(
        len(rows) + 2,
        0,
        "Development data = the reference of this task was used to write a lesson, so a later run on it is not an independent test.",
    )

    ws = wb.add_worksheet("Curve")
    cols = (("n", "Task number"), ("task_id", "Task"), ("baseline_cum_pct", "Plain Copilot (baseline) %"),
            ("factory_cum_pct", "Factory %"), ("learning_cum_pct", "Factory that learns %"),
            ("lessons_in_kit", "Lessons in the kit"))  # fmt: skip
    for c, (_, title) in enumerate(cols):
        ws.write(0, c, title, head)
    for r, p in enumerate(curve, start=1):
        for c, (key, _) in enumerate(cols):
            if p.get(key) is not None:
                ws.write(r, c, p[key])
    ws.set_column(0, 1, 22)
    ws.set_column(2, 5, 20)
    if curve:
        chart = wb.add_chart({"type": "line"})
        for c, key in ((2, "baseline"), (3, "factory"), (4, "learning")):
            chart.add_series({
                "name": ["Curve", 0, c],
                "categories": ["Curve", 1, 0, len(curve), 0],
                "values": ["Curve", 1, c, len(curve), c],
                "line": {"color": COLORS[key], "width": 2.5},
                "smooth": True,
            })  # fmt: skip
        chart.set_title({"name": "Share of tasks fixed so far (cumulative)"})
        chart.set_x_axis({"name": "Task number, oldest to latest"})
        chart.set_y_axis({"name": "% of tasks passed", "min": 0, "max": 100})
        chart.set_size({"width": 760, "height": 380})
        ws.insert_chart(2, 7, chart)
    wb.close()
    return buf.getvalue()


def curve_svg(settings: Settings) -> str:
    """The improvement curve as a standalone SVG: Plain Copilot, Factory and Factory that learns, 0 to 100%."""
    curve = curve_points(settings)
    w, h, left, top, plot_w, plot_h = 760, 400, 56, 36, 680, 280
    n = len(curve)

    def x(i: int) -> float:
        return left + (plot_w * i / (n - 1) if n > 1 else 0)

    def y(pct: float) -> float:
        return top + plot_h * (1 - pct / 100)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        'font-family="Helvetica, Arial, sans-serif" font-size="12">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{left}" y="22" font-size="15" font-weight="bold" fill="#222">'
        "Share of tasks fixed so far (cumulative)</text>",
    ]
    for pct in (0, 25, 50, 75, 100):
        parts.append(
            f'<line x1="{left}" y1="{y(pct):.1f}" x2="{left + plot_w}" y2="{y(pct):.1f}" stroke="#ddd"/>'
        )
        parts.append(f'<text x="{left - 8}" y="{y(pct) + 4:.1f}" text-anchor="end" fill="#444">{pct}%</text>')
    for i, p in enumerate(curve):
        parts.append(
            f'<text x="{x(i):.1f}" y="{top + plot_h + 18}" text-anchor="middle" fill="#444">{p["n"]}</text>'
        )
    parts.append(
        f'<text x="{left + plot_w / 2}" y="{top + plot_h + 40}" text-anchor="middle" fill="#444">'
        "task number, oldest to latest</text>"
    )
    legend_x = left
    for _, key, label in SETUPS:
        pts = [
            (x(i), y(p[f"{key}_cum_pct"])) for i, p in enumerate(curve) if p.get(f"{key}_cum_pct") is not None
        ]
        if len(pts) > 1:
            parts.append(
                f'<path d="{smooth_path(pts)}" fill="none" stroke="{COLORS[key]}" stroke-width="3"/>'
            )
        for px, py in pts:
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.5" fill="{COLORS[key]}"/>')
        parts.append(f'<rect x="{legend_x}" y="{h - 26}" width="14" height="4" fill="{COLORS[key]}"/>')
        parts.append(f'<text x="{legend_x + 20}" y="{h - 21}" fill="#222">{label}</text>')
        legend_x += 230
    parts.append("</svg>")
    return "\n".join(parts)


def export_results(settings: Settings, out_dir: Path | None = None) -> dict[str, Path]:
    """Write results.xlsx and curve.svg for all tasks. Returns where they were written."""
    out = out_dir or settings.root / "exports" / f"results-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    xlsx, svg = out / "results.xlsx", out / "curve.svg"
    xlsx.write_bytes(workbook_bytes(settings))
    svg.write_text(curve_svg(settings))
    return {"workbook": xlsx, "graph": svg}
