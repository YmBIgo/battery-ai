import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

try:
    import pandas as pd
except ModuleNotFoundError:
    raise SystemExit("pandas is not installed. Run: python -m pip install pandas") from None


REQUIRED_COLUMNS = ["time_s", "terminal_voltage"]

OPTIONAL_COLUMNS = {
    "negative_solid_lithium_concentration": "mol.m-3",
    "positive_solid_lithium_concentration": "mol.m-3",
    "electrolyte_concentration": "mol.m-3",
    "negative_overpotential": "V",
    "positive_overpotential": "V",
    "heat_generation": "W.m-3",
    "lithium_plating": "mol.m-3",
    "sei_growth": "m",
    "temperature_c": "degC",
    "temperature_k": "K",
    "stress": "Pa",
    "current": "A",
    "capacity": "A.h",
    "energy": "W.h",
}


@dataclass(frozen=True)
class EvaluationConfig:
    min_voltage: float = 2.5
    max_voltage: float = 4.2
    max_temperature_c: float = 80.0
    expected_final_time_s: float | None = None
    min_completion_ratio: float = 0.999
    min_slope_dt_s: float = 1.0e-3
    voltage_violation_weight: float = 1000.0
    temperature_violation_weight: float = 1000.0
    lithium_plating_weight: float = 10.0
    lithium_plating_growth_weight: float = 10.0
    sei_growth_weight: float = 1.0e9
    heat_weight: float = 1.0e-4
    overpotential_weight: float = 1.0
    early_stop_weight: float = 10000.0
    nonfinite_weight: float = 10000.0


def evaluate_trace(csv_path: str | Path, config: EvaluationConfig) -> dict[str, Any]:
    csv_path = Path(csv_path)
    trace = pd.read_csv(csv_path)
    validate_trace(trace)

    metrics: dict[str, Any] = {
        "csv": str(csv_path),
        "config": asdict(config),
        "columns": list(trace.columns),
        "missing_optional_columns": [
            column for column in OPTIONAL_COLUMNS if column not in trace.columns
        ],
        "rows": int(len(trace)),
    }

    add_time_metrics(metrics, trace, config)
    add_voltage_metrics(metrics, trace, config)
    add_optional_signal_metrics(metrics, trace, config)
    add_requested_metrics(metrics, trace)
    add_quality_metrics(metrics, trace)
    metrics["score_terms"] = score_terms(metrics, config)
    metrics["score"] = float(sum(metrics["score_terms"].values()))
    return make_json_safe(metrics)


def validate_trace(trace: pd.DataFrame) -> None:
    missing = [column for column in REQUIRED_COLUMNS if column not in trace.columns]
    if missing:
        raise ValueError(f"CSV is missing required columns: {missing}")
    if len(trace) < 2:
        raise ValueError("CSV must contain at least two data rows")


def add_time_metrics(
    metrics: dict[str, Any],
    trace: pd.DataFrame,
    config: EvaluationConfig,
) -> None:
    time = trace["time_s"]
    final_time = float(time.iloc[-1])
    expected = config.expected_final_time_s
    if expected is None:
        expected = final_time

    completion_ratio = safe_ratio(final_time, expected)
    metrics["time"] = {
        "start_s": float(time.iloc[0]),
        "final_s": final_time,
        "duration_s": final_time - float(time.iloc[0]),
        "expected_final_time_s": expected,
        "completion_ratio": completion_ratio,
        "completed": completion_ratio >= config.min_completion_ratio,
        "monotonic": bool(time.is_monotonic_increasing),
    }


def add_voltage_metrics(
    metrics: dict[str, Any],
    trace: pd.DataFrame,
    config: EvaluationConfig,
) -> None:
    voltage = trace["terminal_voltage"]
    upper_violation = (voltage - config.max_voltage).clip(lower=0.0)
    lower_violation = (config.min_voltage - voltage).clip(lower=0.0)
    violation = upper_violation + lower_violation

    metrics["voltage"] = {
        "unit": "V",
        "initial": float(voltage.iloc[0]),
        "final": float(voltage.iloc[-1]),
        "min": float(voltage.min()),
        "max": float(voltage.max()),
        "max_upper_violation": float(upper_violation.max()),
        "max_lower_violation": float(lower_violation.max()),
        "max_violation": float(violation.max()),
        "violation_count": int((violation > 0).sum()),
        "violation_time_s": duration_where(trace, violation > 0),
        "violation_area_v_s": integrate(trace, violation),
        "max_abs_slope_v_per_s": max_abs_slope(trace, voltage, config.min_slope_dt_s),
        "min_slope_dt_s": config.min_slope_dt_s,
    }


def add_optional_signal_metrics(
    metrics: dict[str, Any],
    trace: pd.DataFrame,
    config: EvaluationConfig,
) -> None:
    for column, unit in OPTIONAL_COLUMNS.items():
        if column not in trace.columns:
            continue

        values = trace[column]
        signal_metrics: dict[str, Any] = {
            "unit": unit,
            "initial": float(values.iloc[0]),
            "final": float(values.iloc[-1]),
            "min": float(values.min()),
            "max": float(values.max()),
            "mean": float(values.mean()),
            "integral": integrate(trace, values),
            "positive_delta_sum": positive_delta_sum(values),
            "max_abs_slope_per_s": max_abs_slope(trace, values, config.min_slope_dt_s),
            "min_slope_dt_s": config.min_slope_dt_s,
        }

        if column == "temperature_c":
            violation = (values - config.max_temperature_c).clip(lower=0.0)
            signal_metrics.update(temperature_violation_metrics(trace, violation, "degC.s"))
        elif column == "temperature_k":
            max_temperature_k = config.max_temperature_c + 273.15
            violation = (values - max_temperature_k).clip(lower=0.0)
            signal_metrics.update(temperature_violation_metrics(trace, violation, "K.s"))
        elif column == "capacity":
            signal_metrics["largest_drop"] = largest_drop(values)

        metrics[column] = signal_metrics

    if "negative_overpotential" in trace.columns and "positive_overpotential" in trace.columns:
        total = trace["negative_overpotential"].abs() + trace["positive_overpotential"].abs()
        metrics["overpotential"] = {
            "unit": "V",
            "max_abs_sum": float(total.max()),
            "mean_abs_sum": float(total.mean()),
            "integral_abs_sum_v_s": integrate(trace, total),
        }


def add_requested_metrics(metrics: dict[str, Any], trace: pd.DataFrame) -> None:
    requested: dict[str, Any] = {
        "np_ratio": {
            "value": None,
            "note": "N/P ratio requires electrode areal capacities; not available from the trace CSV alone.",
        },
        "electrode_utilization": {
            "value": None,
            "note": (
                "True utilization requires stoichiometry limits or active-material capacities. "
                "Concentration swing is reported as a proxy when concentration columns exist."
            ),
        },
        "discharge_capacity_ah": {
            "value": None,
            "unit": "A.h",
        },
        "discharge_energy_wh": {
            "value": None,
            "unit": "W.h",
        },
        "energy_density": {
            "value": None,
            "note": "Energy density requires cell mass or volume; not available from the trace CSV.",
        },
        "sei_growth_delta": {
            "value": None,
            "unit": metrics.get("sei_growth", {}).get("unit"),
        },
        "lithium_plating_max": {
            "value": None,
            "unit": metrics.get("lithium_plating", {}).get("unit"),
        },
        "max_temperature_c": {
            "value": None,
            "unit": "degC",
        },
    }

    if "negative_solid_lithium_concentration" in metrics:
        negative = metrics["negative_solid_lithium_concentration"]
        requested["electrode_utilization"]["negative_concentration_swing"] = {
            "unit": negative["unit"],
            "value": float(negative["max"]) - float(negative["min"]),
            "relative_to_initial": safe_ratio(
                float(negative["max"]) - float(negative["min"]),
                abs(float(negative["initial"])),
            ),
        }
    if "positive_solid_lithium_concentration" in metrics:
        positive = metrics["positive_solid_lithium_concentration"]
        requested["electrode_utilization"]["positive_concentration_swing"] = {
            "unit": positive["unit"],
            "value": float(positive["max"]) - float(positive["min"]),
            "relative_to_initial": safe_ratio(
                float(positive["max"]) - float(positive["min"]),
                abs(float(positive["initial"])),
            ),
        }

    if "current" in trace.columns:
        discharge_current = trace["current"].clip(lower=0.0)
        requested["discharge_capacity_ah"]["value"] = integrate(trace, discharge_current) / 3600.0
        requested["discharge_energy_wh"]["value"] = (
            integrate(trace, discharge_current * trace["terminal_voltage"]) / 3600.0
        )
    elif "capacity" in metrics:
        capacity = metrics["capacity"]
        requested["discharge_capacity_ah"]["value"] = max(
            float(capacity["max"]) - float(capacity["min"]),
            0.0,
        )

    if "energy" in metrics:
        energy = metrics["energy"]
        energy_delta = max(
            float(energy["max"]) - float(energy["min"]),
            0.0,
        )
        if energy_delta > 0:
            requested["discharge_energy_wh"]["value"] = energy_delta

    if "sei_growth" in metrics:
        sei = metrics["sei_growth"]
        requested["sei_growth_delta"]["value"] = max(
            float(sei["final"]) - float(sei["initial"]),
            0.0,
        )

    if "lithium_plating" in metrics:
        requested["lithium_plating_max"]["value"] = max(
            float(metrics["lithium_plating"]["max"]),
            0.0,
        )

    if "temperature_c" in metrics:
        requested["max_temperature_c"]["value"] = float(metrics["temperature_c"]["max"])
    elif "temperature_k" in metrics:
        requested["max_temperature_c"]["value"] = float(metrics["temperature_k"]["max"]) - 273.15

    metrics["requested_metrics"] = requested


def temperature_violation_metrics(
    trace: pd.DataFrame,
    violation: pd.Series,
    area_unit: str,
) -> dict[str, Any]:
    return {
        "max_limit_violation": float(violation.max()),
        "limit_violation_count": int((violation > 0).sum()),
        "limit_violation_time_s": duration_where(trace, violation > 0),
        f"limit_violation_area_{area_unit}": integrate(trace, violation),
    }


def add_quality_metrics(metrics: dict[str, Any], trace: pd.DataFrame) -> None:
    nonfinite_by_column: dict[str, int] = {}
    for column in trace.columns:
        invalid = trace[column].isna()
        count = int(invalid.sum())
        if count:
            nonfinite_by_column[column] = count

    metrics["quality"] = {
        "nan_count": int(sum(nonfinite_by_column.values())),
        "nan_count_by_column": nonfinite_by_column,
    }


def score_terms(metrics: dict[str, Any], config: EvaluationConfig) -> dict[str, float]:
    terms = {
        "voltage_violation": -config.voltage_violation_weight
        * float(metrics["voltage"]["violation_area_v_s"]),
        "early_stop": -config.early_stop_weight
        * max(1.0 - float(metrics["time"]["completion_ratio"]), 0.0),
        "nonfinite": -config.nonfinite_weight * float(metrics["quality"]["nan_count"]),
    }

    temperature_penalty = 0.0
    if "temperature_c" in metrics:
        temperature_penalty += float(
            metrics["temperature_c"]["limit_violation_area_degC.s"]
        )
    if "temperature_k" in metrics:
        temperature_penalty += float(metrics["temperature_k"]["limit_violation_area_K.s"])
    terms["temperature_violation"] = -config.temperature_violation_weight * temperature_penalty

    if "lithium_plating" in metrics:
        terms["lithium_plating_peak"] = -config.lithium_plating_weight * max(
            float(metrics["lithium_plating"]["max"]),
            0.0,
        )
        terms["lithium_plating_growth"] = -config.lithium_plating_growth_weight * float(
            metrics["lithium_plating"]["positive_delta_sum"]
        )
    else:
        terms["lithium_plating_peak"] = 0.0
        terms["lithium_plating_growth"] = 0.0

    if "sei_growth" in metrics:
        sei_delta = max(
            float(metrics["sei_growth"]["final"]) - float(metrics["sei_growth"]["initial"]),
            0.0,
        )
        terms["sei_growth"] = -config.sei_growth_weight * sei_delta
    else:
        terms["sei_growth"] = 0.0

    if "heat_generation" in metrics:
        terms["heat_generation"] = -config.heat_weight * max(
            float(metrics["heat_generation"]["max"]),
            0.0,
        )
    else:
        terms["heat_generation"] = 0.0

    if "overpotential" in metrics:
        terms["overpotential"] = -config.overpotential_weight * float(
            metrics["overpotential"]["max_abs_sum"]
        )
    else:
        terms["overpotential"] = 0.0

    return terms


def integrate(trace: pd.DataFrame, values: pd.Series) -> float:
    time = trace["time_s"]
    total = 0.0
    previous_time = float(time.iloc[0])
    previous_value = float(values.iloc[0])
    for index in range(1, len(trace)):
        current_time = float(time.iloc[index])
        current_value = float(values.iloc[index])
        dt = max(current_time - previous_time, 0.0)
        total += 0.5 * (previous_value + current_value) * dt
        previous_time = current_time
        previous_value = current_value
    return float(total)


def duration_where(trace: pd.DataFrame, mask: pd.Series) -> float:
    time = trace["time_s"]
    total = 0.0
    for index in range(1, len(trace)):
        if bool(mask.iloc[index - 1]) or bool(mask.iloc[index]):
            total += max(float(time.iloc[index] - time.iloc[index - 1]), 0.0)
    return float(total)


def positive_delta_sum(values: pd.Series) -> float:
    deltas = values.diff().fillna(0.0)
    return float(deltas.clip(lower=0.0).sum())


def largest_drop(values: pd.Series) -> float:
    deltas = values.diff().fillna(0.0)
    return float(deltas.min())


def max_abs_slope(
    trace: pd.DataFrame,
    values: pd.Series,
    min_dt_s: float = 1.0e-3,
) -> float:
    time_delta = trace["time_s"].diff()
    value_delta = values.diff().abs()
    slopes = value_delta[time_delta >= min_dt_s] / time_delta[time_delta >= min_dt_s]
    if slopes.empty:
        return 0.0
    return float(slopes.max())


def safe_ratio(value: float, denominator: float) -> float:
    if denominator <= 0:
        return 1.0
    return value / denominator


def make_json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: make_json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [make_json_safe(item) for item in value]
    if hasattr(value, "item"):
        return value.item()
    return value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="results/sample.csv")
    parser.add_argument("--out")
    parser.add_argument("--min-voltage", type=float, default=2.5)
    parser.add_argument("--max-voltage", type=float, default=4.2)
    parser.add_argument("--max-temperature-c", type=float, default=80.0)
    parser.add_argument("--expected-final-time-s", type=float)
    parser.add_argument("--min-slope-dt-s", type=float, default=1.0e-3)
    args = parser.parse_args()

    config = EvaluationConfig(
        min_voltage=args.min_voltage,
        max_voltage=args.max_voltage,
        max_temperature_c=args.max_temperature_c,
        expected_final_time_s=args.expected_final_time_s,
        min_slope_dt_s=args.min_slope_dt_s,
    )
    metrics = evaluate_trace(args.csv, config)
    encoded = json.dumps(metrics, ensure_ascii=False, indent=2)

    if args.out:
        output_path = Path(args.out)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(f"{encoded}\n", encoding="utf8")
        print(f"wrote {output_path}")
    else:
        print(encoded)


if __name__ == "__main__":
    main()
