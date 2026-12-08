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
from factory_poc.services import dataset, metrics, outcome, reference, run_store
from factory_poc.services.chart import smooth_path

SETUPS = (
    (Configuration.BASELINE, "baseline", "Plain Copilot (baseline)"),
    (Configuration.FACTORY, "factory", "Factory"),
    (Configuration.LEARNING_FACTORY, "learning", "Factory that learns and updates its kit"),
)
COLORS = {"baseline": "#1f2f5f", "factory": "#e08a2c", "learning": "#22aa77"}
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NOTES = (
    "Pass rate = passes / eligible tasks. The eligible task set is the same for every setup: a task is eligible "
    "when every setup that has results has a counted first result for it. No-patch runs and timeouts are unresolved "
    "tasks and stay in the denominator. Setup or evaluator errors are listed apart and never count as failures. "
    "Tasks left out are listed below with the reason.",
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


def shown_setups(settings: Settings) -> tuple[tuple[Configuration, str, str], ...]:
    """The setups to show. Plain Copilot and the Factory that learns come first; the plain Factory is an
    optional later run, so it is left out until it has counted results."""
    has_factory = any(cfg is Configuration.FACTORY for (_, cfg) in first_results(settings))
    return tuple(x for x in SETUPS if x[0] is not Configuration.FACTORY or has_factory)


def comparison(settings: Settings) -> dict[str, Any]:
    """The primary comparison on ONE eligible task set, the same for every setup that has results.

    A task is eligible when every setup that has results has a counted first result for it. Held-out tasks are
    kept apart. A task left out is listed with the reason (a setup or evaluator error, or no counted result
    yet), so every exclusion is explained. No-patch runs and timeouts are counted runs that did not pass, so
    they stay in the denominator. Setup errors never count as failures. Each score is the first result on
    each task, with the kit used at that time.
    """
    held = set(settings.held_out_tasks)
    sequence = [t for t in task_order(settings) if t not in held]
    first = first_results(settings)
    configs = [c for c, _, _ in SETUPS]
    active = [c for c in configs if any((t, c) in first for t in sequence)]
    setup_errors: set[tuple[str, Configuration]] = {
        (r.task_id, r.configuration)
        for r in run_store.list_runs(settings)
        if metrics._in_experiment(settings, r)  # noqa: SLF001
        and (r.task_status == "setup_error" or r.outcome == "infra_error")
    }
    eligible = [t for t in sequence if active and all((t, c) in first for c in active)]
    left_out = []
    for t in sequence:
        if t in eligible or not any((t, c) in first for c in active):
            continue
        why = []
        for c in active:
            if (t, c) not in first:
                label = next(lab for cfg, _, lab in SETUPS if cfg is c)
                kind = "setup or evaluator error" if (t, c) in setup_errors else "no counted result yet"
                why.append(f"{label}: {kind}")
        left_out.append({"task_id": t, "reason": "; ".join(why)})
    by_setup: dict[str, Any] = {}
    for c, key, label in SETUPS:
        results = [first[(t, c)] for t in eligible if (t, c) in first]
        counts = dict.fromkeys(outcome.CATEGORIES, 0)
        for r in results:
            if r.outcome in counts:
                counts[r.outcome] += 1
        passes = sum(1 for r in results if r.resolved)
        by_setup[key] = {
            "label": label,
            "active": c in active,
            "attempted": sum(1 for t in sequence if (t, c) in first),
            "eligible": len(results),
            "passes": passes,
            "pass_rate_pct": round(100 * passes / len(results), 1) if results else None,
            "counts": counts,
            "infrastructure_errors": len({t for t, cfg in setup_errors if cfg is c and t in sequence}),
        }
    base = by_setup["baseline"]
    for key, block in by_setup.items():
        block["more_tasks_than_baseline"] = None
        block["points_vs_baseline"] = None
        if key != "baseline" and block["active"] and base["active"] and base["eligible"]:
            block["more_tasks_than_baseline"] = block["passes"] - base["passes"]
            block["points_vs_baseline"] = round(block["pass_rate_pct"] - base["pass_rate_pct"], 1)
    return {"eligible_tasks": eligible, "left_out": left_out, "by_setup": by_setup, "held_out": sorted(held)}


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
    """Per setup: attempted, passes, regressions, other failures, no-patch or timeouts, infra errors, and the
    pass rate over the one eligible task set shared by every setup."""
    cmp = comparison(settings)
    summary = metrics.compute(settings)["summary"]
    rows = []
    for _, key, label in shown_setups(settings):
        b = cmp["by_setup"][key]
        c = b["counts"]
        name = {"baseline": "baseline", "factory": "factory", "learning": "learning_factory"}[key]
        rows.append(
            {
                "setup": label,
                "attempted": b["attempted"],
                "eligible": b["eligible"],
                "passes": b["passes"],
                "fixed_with_regression": c["regression"],
                "other_failures": c["failed"],
                "no_patch_or_timeout": c["no_patch"] + c["timeout"],
                "infrastructure_errors": b["infrastructure_errors"],
                "pass_rate_pct": b["pass_rate_pct"],
                "more_tasks": b["more_tasks_than_baseline"],
                "points": b["points_vs_baseline"],
                "credits": summary[name]["credits"],
            }
        )
    return rows


def curve_points(settings: Settings) -> list[dict[str, Any]]:
    return metrics.compute(settings)["curve"]  # type: ignore[no-any-return]


SUMMARY_COLUMNS = (
    ("setup", "Setup"),
    ("attempted", "Attempted tasks"),
    ("eligible", "Eligible tasks (same set for every setup)"),
    ("passes", "Passes (eligible tasks)"),
    ("fixed_with_regression", "Issue fixed, regression introduced"),
    ("other_failures", "Other failures"),
    ("no_patch_or_timeout", "No patch or timeout"),
    ("infrastructure_errors", "Infrastructure errors (not in the rate)"),
    ("pass_rate_pct", "Pass rate % (eligible tasks)"),
    ("more_tasks", "Passes vs plain Copilot (tasks)"),
    ("points", "Pass rate vs plain Copilot (percentage points)"),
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
    last = len(SUMMARY_COLUMNS) - 1
    for i, note in enumerate(NOTES):
        ws.merge_range(len(summary) + 4 + i, 0, len(summary) + 4 + i, last, note, wrap)
        ws.set_row(len(summary) + 4 + i, 46)
    left = comparison(settings)["left_out"]
    at = len(summary) + 5 + len(NOTES)
    ws.write(at, 0, "Tasks left out of the comparison", head)
    ws.write(at, 1, "Reason", head)
    if not left:
        ws.write(at + 1, 0, "none")
    for i, item in enumerate(left, start=1):
        ws.write(at + i, 0, item["task_id"])
        ws.merge_range(at + i, 1, at + i, last, item["reason"], wrap)

    ws = wb.add_worksheet("Results")
    titles = ["#", "Task", "Development data", "Different approach (review only)"]
    setups = shown_setups(settings)
    for _, _, label in setups:
        titles += [f"{label}: result", "task status", "outcome", "kit"]
    for c, t in enumerate(titles):
        ws.write(0, c, t, head)
    for r, row in enumerate(rows, start=1):
        ws.write(r, 0, row["n"])
        ws.write(r, 1, row["task_id"])
        ws.write(r, 2, "yes" if row["development"] else "")
        ws.write(r, 3, row["approach"], wrap)
        c = 4
        for _, key, _ in setups:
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
    cols = [("n", "Task number"), ("task_id", "Task")]
    for _, key, label in setups:
        cols.append((f"{key}_cum_pct", f"{label} %"))
    cols.append(("lessons_in_kit", "Lessons in the kit"))
    for c, (_, title) in enumerate(cols):
        ws.write(0, c, title, head)
    for r, p in enumerate(curve, start=1):
        for c, (key, _) in enumerate(cols):
            if p.get(key) is not None:
                ws.write(r, c, p[key])
    ws.set_column(0, 1, 22)
    ws.set_column(2, len(cols), 20)
    if curve:
        chart = wb.add_chart({"type": "line"})
        for c, (_, key, _) in enumerate(setups, start=2):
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
    for _, key, label in shown_setups(settings):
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
