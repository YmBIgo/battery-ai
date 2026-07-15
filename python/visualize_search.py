import argparse
import csv
import json
import math
import re
from pathlib import Path
from typing import Any


METHODS = [
    ("random", "Random search", "#2563eb"),
    ("optuna", "Optuna", "#dc2626"),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--random-summary", default="build/search/random/summary.json")
    parser.add_argument("--optuna-summary", default="build/search/optuna/summary.json")
    parser.add_argument("--out-dir", default="build/search/visualization")
    parser.add_argument("--max-trials", type=int, default=10)
    parser.add_argument(
        "--start-trial",
        type=int,
        default=1,
        help="first 1-based trial number to include",
    )
    parser.add_argument(
        "--end-trial",
        type=int,
        help="last 1-based trial number to include",
    )
    args = parser.parse_args()
    if args.start_trial < 1:
        raise ValueError("--start-trial must be 1 or greater")
    end_trial = args.end_trial if args.end_trial is not None else args.max_trials
    if end_trial < args.start_trial:
        raise ValueError("--end-trial must be greater than or equal to --start-trial")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    series = {
        "random": load_series(Path(args.random_summary), args.start_trial, end_trial),
        "optuna": load_series(Path(args.optuna_summary), args.start_trial, end_trial),
    }

    rows = build_rows(series)
    write_csv(out_dir / "search_progress.csv", rows)
    write_svg(out_dir / "score_progress.svg", series, args.start_trial, end_trial)
    write_json(out_dir / "search_progress.json", rows)
    write_json(out_dir / "improvement_summary.json", summarize(series))

    print(f"wrote {out_dir / 'score_progress.svg'}")
    print(f"wrote {out_dir / 'search_progress.csv'}")
    print(f"wrote {out_dir / 'improvement_summary.json'}")


def load_series(summary_path: Path, start_trial: int, end_trial: int) -> list[dict[str, Any]]:
    if not summary_path.exists():
        return []

    with summary_path.open(encoding="utf-8") as file:
        summary = json.load(file)

    items = [item for item in summary.get("results", []) if trial_index(item) is not None]
    items.sort(key=lambda item: trial_index(item) or 0)

    best_score = None
    best_trial = None
    series = []
    for item in items:
        iteration = (trial_index(item) or 0) + 1
        score = number_or_none(item.get("score"))
        if score is not None and (best_score is None or score > best_score):
            best_score = score
            best_trial = item.get("trial")

        if iteration < start_trial or iteration > end_trial:
            continue

        series.append(
            {
                "iteration": iteration,
                "trial": item.get("trial"),
                "status": item.get("status"),
                "score": score,
                "best_score": best_score,
                "best_trial": best_trial,
                "trial_dir": item.get("trial_dir"),
                "metrics": item.get("metrics"),
                "design": item.get("design"),
            }
        )
    return series


def trial_index(item: dict[str, Any]) -> int | None:
    match = re.search(r"(\d+)$", str(item.get("trial", "")))
    if not match:
        return None
    return int(match.group(1))


def number_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def build_rows(series: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    rows = []
    for method, points in series.items():
        first_score = next((point["score"] for point in points if point["score"] is not None), None)
        for point in points:
            requested = load_requested_metrics(point.get("metrics"))
            improvement = None
            if first_score is not None and point["best_score"] is not None:
                improvement = point["best_score"] - first_score
            rows.append(
                {
                    "method": method,
                    "iteration": point["iteration"],
                    "trial": point["trial"],
                    "status": point["status"],
                    "score": point["score"],
                    "best_score": point["best_score"],
                    "best_trial": point["best_trial"],
                    "best_score_improvement_from_first": improvement,
                    "trial_dir": point["trial_dir"],
                    "metrics": point["metrics"],
                    "design": point["design"],
                    "discharge_capacity_ah": requested.get("discharge_capacity_ah"),
                    "discharge_energy_wh": requested.get("discharge_energy_wh"),
                    "sei_growth_delta": requested.get("sei_growth_delta"),
                    "lithium_plating_max": requested.get("lithium_plating_max"),
                    "max_temperature_c": requested.get("max_temperature_c"),
                }
            )
    return rows


def load_requested_metrics(metrics_path: str | None) -> dict[str, float | None]:
    if not metrics_path:
        return {}
    path = Path(metrics_path)
    if not path.exists():
        return {}
    try:
        with path.open(encoding="utf-8") as file:
            metrics = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}

    requested = metrics.get("requested_metrics", {})
    return {
        "discharge_capacity_ah": nested_value(requested, "discharge_capacity_ah"),
        "discharge_energy_wh": nested_value(requested, "discharge_energy_wh"),
        "sei_growth_delta": nested_value(requested, "sei_growth_delta"),
        "lithium_plating_max": nested_value(requested, "lithium_plating_max"),
        "max_temperature_c": nested_value(requested, "max_temperature_c"),
    }


def nested_value(metrics: dict[str, Any], key: str) -> float | None:
    item = metrics.get(key)
    if not isinstance(item, dict):
        return None
    return number_or_none(item.get("value"))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames = [
        "method",
        "iteration",
        "trial",
        "status",
        "score",
        "best_score",
        "best_trial",
        "best_score_improvement_from_first",
        "trial_dir",
        "metrics",
        "design",
        "discharge_capacity_ah",
        "discharge_energy_wh",
        "sei_growth_delta",
        "lithium_plating_max",
        "max_temperature_c",
    ]
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.write("\n")


def summarize(series: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    summary = {}
    for method, points in series.items():
        scored = [point for point in points if point["score"] is not None]
        if not scored:
            summary[method] = {"trial_count": len(points), "scored_count": 0}
            continue

        first = scored[0]
        last = scored[-1]
        best = max(scored, key=lambda point: point["score"])
        summary[method] = {
            "trial_count": len(points),
            "scored_count": len(scored),
            "first_score": first["score"],
            "last_score": last["score"],
            "best_score": best["score"],
            "best_trial": best["trial"],
            "best_iteration": best["iteration"],
            "best_score_improvement_from_first": best["score"] - first["score"],
        }
    return summary


def write_svg(
    path: Path,
    series: dict[str, list[dict[str, Any]]],
    start_trial: int,
    end_trial: int,
) -> None:
    width = 1040
    height = 620
    margin_left = 92
    margin_right = 48
    margin_top = 54
    margin_bottom = 86
    plot_width = width - margin_left - margin_right
    plot_height = height - margin_top - margin_bottom

    values = [
        value
        for points in series.values()
        for point in points
        for value in (point["score"], point["best_score"])
        if value is not None
    ]
    if not values:
        values = [0.0, 1.0]
    min_y = min(values)
    max_y = max(values)
    if min_y == max_y:
        min_y -= 1.0
        max_y += 1.0
    padding = (max_y - min_y) * 0.08
    min_y -= padding
    max_y += padding
    span = end_trial - start_trial

    def x_at(iteration: int) -> float:
        if span <= 0:
            return margin_left + plot_width / 2
        return margin_left + (iteration - start_trial) * plot_width / span

    def y_at(value: float) -> float:
        return margin_top + (max_y - value) * plot_height / (max_y - min_y)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{margin_left}" y="30" font-family="Arial, sans-serif" font-size="20" font-weight="700" fill="#111827">Search score progress</text>',
        f'<text x="{margin_left}" y="52" font-family="Arial, sans-serif" font-size="13" fill="#4b5563">Trials {start_trial}-{end_trial}. Higher score is better. Solid lines show best-so-far; faint points show each trial score.</text>',
    ]

    for i in range(6):
        ratio = i / 5
        y = margin_top + ratio * plot_height
        value = max_y - ratio * (max_y - min_y)
        parts.append(f'<line x1="{margin_left}" y1="{y:.2f}" x2="{width - margin_right}" y2="{y:.2f}" stroke="#e5e7eb"/>')
        parts.append(f'<text x="{margin_left - 10}" y="{y + 4:.2f}" text-anchor="end" font-family="Arial, sans-serif" font-size="12" fill="#6b7280">{format_number(value)}</text>')

    for iteration in tick_values(start_trial, end_trial):
        x = x_at(iteration)
        parts.append(f'<line x1="{x:.2f}" y1="{margin_top}" x2="{x:.2f}" y2="{height - margin_bottom}" stroke="#f3f4f6"/>')
        parts.append(f'<text x="{x:.2f}" y="{height - margin_bottom + 24}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#6b7280">{iteration}</text>')

    parts.append(f'<line x1="{margin_left}" y1="{height - margin_bottom}" x2="{width - margin_right}" y2="{height - margin_bottom}" stroke="#9ca3af"/>')
    parts.append(f'<line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" y2="{height - margin_bottom}" stroke="#9ca3af"/>')
    parts.append(f'<text x="{(margin_left + width - margin_right) / 2:.2f}" y="{height - 24}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#374151">Trial count</text>')
    parts.append(f'<text transform="translate(24 {(margin_top + height - margin_bottom) / 2:.2f}) rotate(-90)" text-anchor="middle" font-family="Arial, sans-serif" font-size="13" fill="#374151">Score</text>')

    legend_x = width - margin_right - 210
    legend_y = 28
    for offset, (method, label, color) in enumerate(METHODS):
        y = legend_y + offset * 24
        parts.append(f'<line x1="{legend_x}" y1="{y}" x2="{legend_x + 30}" y2="{y}" stroke="{color}" stroke-width="3"/>')
        parts.append(f'<circle cx="{legend_x + 15}" cy="{y}" r="4" fill="{color}" opacity="0.35"/>')
        parts.append(f'<text x="{legend_x + 40}" y="{y + 4}" font-family="Arial, sans-serif" font-size="13" fill="#111827">{label}</text>')

    for method, _label, color in METHODS:
        points = series.get(method, [])
        score_points = [
            (x_at(point["iteration"]), y_at(point["score"]))
            for point in points
            if point["score"] is not None
        ]
        best_points = [
            (x_at(point["iteration"]), y_at(point["best_score"]))
            for point in points
            if point["best_score"] is not None
        ]
        for x, y in score_points:
            parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{color}" opacity="0.35"/>')
        if len(best_points) >= 2:
            path_data = " ".join(
                f"{'M' if index == 0 else 'L'} {x:.2f} {y:.2f}"
                for index, (x, y) in enumerate(best_points)
            )
            parts.append(f'<path d="{path_data}" fill="none" stroke="{color}" stroke-width="3"/>')
        elif len(best_points) == 1:
            x, y = best_points[0]
            parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="5" fill="{color}"/>')

    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def tick_values(start: int, end: int, max_ticks: int = 10) -> list[int]:
    if start == end:
        return [start]
    count = end - start + 1
    if count <= max_ticks:
        return list(range(start, end + 1))
    step = math.ceil((count - 1) / (max_ticks - 1))
    ticks = list(range(start, end + 1, step))
    if ticks[-1] != end:
        ticks.append(end)
    return ticks


def format_number(value: float) -> str:
    if abs(value) >= 1000000:
        return f"{value:.2e}"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    if abs(value) >= 10:
        return f"{value:.1f}"
    return f"{value:.3f}"


if __name__ == "__main__":
    main()
