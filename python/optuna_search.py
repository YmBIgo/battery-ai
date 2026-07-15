import argparse
import json
import time
from pathlib import Path
from typing import Any

try:
    import optuna
except ModuleNotFoundError:
    raise SystemExit("optuna is not installed. Run: python -m pip install optuna") from None

from design_to_dsl import validate_design
from generate_design import DEFAULT_SPACE, read_space, round_float, validate_cross_constraints
from random_search import summarize_trial, write_summary
from run_trial import run_trial, write_json


FAILED_TRIAL_SCORE = -1.0e12


def optuna_search(
    *,
    out_dir: Path,
    trials: int,
    seed: int | None,
    timeout_s: float,
    expected_final_time_s: float | None,
    space_path: str | None,
    storage: str | None,
    study_name: str,
) -> dict[str, Any]:
    started_at = time.time()
    if trials < 1:
        raise ValueError("--trials must be 1 or greater")

    out_dir.mkdir(parents=True, exist_ok=True)
    space = read_space(space_path)
    sampler = optuna.samplers.TPESampler(seed=seed)
    study = optuna.create_study(
        direction="maximize",
        sampler=sampler,
        storage=storage,
        study_name=study_name,
        load_if_exists=storage is not None,
    )
    results: list[dict[str, Any]] = []

    def objective(trial: optuna.Trial) -> float:
        trial_name = f"trial_{trial.number:04d}"
        trial_dir = out_dir / trial_name
        design = suggest_design(trial, name=f"Optunaセル{trial.number:04d}", space=space)
        design_path = trial_dir / "candidate.design.json"
        write_json(design_path, design)

        print(f"[{trial.number + 1}/{trials}] running {trial_name}")
        status = run_trial(
            trial_dir=trial_dir,
            design_path=design_path,
            dsl_path=None,
            timeout_s=timeout_s,
            expected_final_time_s=expected_final_time_s,
            simulate=True,
        )
        result = summarize_trial(trial_name, status)
        results.append(result)
        write_summary(out_dir, results, started_at, seed, simulate=True)

        score = float(result.get("score", FAILED_TRIAL_SCORE))
        trial.set_user_attr("status", result["status"])
        trial.set_user_attr("trial_dir", result["trial_dir"])
        trial.set_user_attr("design", result["design"])
        trial.set_user_attr("metrics", result["metrics"])
        trial.set_user_attr("error", result.get("error"))
        print(f"[{trial.number + 1}/{trials}] {trial_name} {result['status']} score={score}")
        return score

    study.optimize(objective, n_trials=trials)
    summary = write_summary(out_dir, results, started_at, seed, simulate=True)
    summary["optuna"] = {
        "study_name": study.study_name,
        "storage": storage,
        "best_trial_number": study.best_trial.number if study.trials else None,
        "best_value": study.best_value if study.trials else None,
        "best_params": study.best_params if study.trials else None,
    }
    write_json(out_dir / "summary.json", summary)
    return summary


def suggest_design(
    trial: "optuna.Trial",
    *,
    name: str,
    space: dict[str, Any] | None = None,
) -> dict[str, Any]:
    space = space or DEFAULT_SPACE
    ambient_temperature_c = suggest_float(
        trial,
        "thermal.ambient_temperature_c",
        space["thermal"]["ambient_temperature_c"],
        digits=2,
    )
    charge_voltage_v = suggest_float(
        trial,
        "experiment.charge_voltage_v",
        space["experiment"]["charge_voltage_v"],
        digits=3,
    )

    design = {
        "name": name,
        "model": suggest_choice(trial, "model", space["model"]),
        "parameter_set": suggest_choice(
            trial,
            "parameter_set",
            space["parameter_set"],
        ),
        "positive_electrode": {
            "thickness_um": suggest_float(
                trial,
                "positive_electrode.thickness_um",
                space["positive_electrode"]["thickness_um"],
                digits=3,
            ),
            "porosity": suggest_float(
                trial,
                "positive_electrode.porosity",
                space["positive_electrode"]["porosity"],
                digits=4,
            ),
            "particle_radius_um": suggest_float(
                trial,
                "positive_electrode.particle_radius_um",
                space["positive_electrode"]["particle_radius_um"],
                digits=3,
            ),
            "active_material_volume_fraction": suggest_float(
                trial,
                "positive_electrode.active_material_volume_fraction",
                space["positive_electrode"]["active_material_volume_fraction"],
                digits=4,
            ),
            "reaction_rate_multiplier": float(suggest_choice(
                trial,
                "positive_electrode.reaction_rate_multiplier",
                space["positive_electrode"]["reaction_rate_multiplier"],
            )),
        },
        "negative_electrode": {
            "thickness_um": suggest_float(
                trial,
                "negative_electrode.thickness_um",
                space["negative_electrode"]["thickness_um"],
                digits=3,
            ),
            "porosity": suggest_float(
                trial,
                "negative_electrode.porosity",
                space["negative_electrode"]["porosity"],
                digits=4,
            ),
            "particle_radius_um": suggest_float(
                trial,
                "negative_electrode.particle_radius_um",
                space["negative_electrode"]["particle_radius_um"],
                digits=3,
            ),
            "active_material_volume_fraction": suggest_float(
                trial,
                "negative_electrode.active_material_volume_fraction",
                space["negative_electrode"]["active_material_volume_fraction"],
                digits=4,
            ),
            "reaction_rate_multiplier": float(suggest_choice(
                trial,
                "negative_electrode.reaction_rate_multiplier",
                space["negative_electrode"]["reaction_rate_multiplier"],
            )),
        },
        "separator": {
            "thickness_um": suggest_float(
                trial,
                "separator.thickness_um",
                space["separator"]["thickness_um"],
                digits=3,
            ),
            "porosity": suggest_float(
                trial,
                "separator.porosity",
                space["separator"]["porosity"],
                digits=4,
            ),
        },
        "thermal": {
            "model": suggest_choice(trial, "thermal.model", space["thermal"]["model"]),
            "ambient_temperature_c": ambient_temperature_c,
            "initial_temperature_c": ambient_temperature_c,
        },
        "degradation": {
            "sei": suggest_choice(trial, "degradation.sei", space["degradation"]["sei"]),
            "lithium_plating": suggest_choice(
                trial,
                "degradation.lithium_plating",
                space["degradation"]["lithium_plating"],
            ),
        },
        "experiment": {
            "charge_rate_c": suggest_float(
                trial,
                "experiment.charge_rate_c",
                space["experiment"]["charge_rate_c"],
                digits=3,
            ),
            "charge_voltage_v": charge_voltage_v,
            "hold_voltage_v": charge_voltage_v,
            "hold_until_c_divisor": suggest_int(
                trial,
                "experiment.hold_until_c_divisor",
                space["experiment"]["hold_until_c_divisor"],
            ),
            "rest_hours": suggest_float(
                trial,
                "experiment.rest_hours",
                space["experiment"]["rest_hours"],
                digits=3,
            ),
            "discharge_rate_c": suggest_float(
                trial,
                "experiment.discharge_rate_c",
                space["experiment"]["discharge_rate_c"],
                digits=3,
            ),
            "discharge_voltage_v": suggest_float(
                trial,
                "experiment.discharge_voltage_v",
                space["experiment"]["discharge_voltage_v"],
                digits=3,
            ),
            "cycles": suggest_int(trial, "experiment.cycles", space["experiment"]["cycles"]),
        },
    }

    validate_cross_constraints(design)
    validate_design(design)
    return design


def suggest_choice(trial: "optuna.Trial", name: str, values: Any) -> Any:
    if not isinstance(values, list):
        return values
    if len(values) == 1:
        return values[0]
    return trial.suggest_categorical(name, values)


def suggest_float(
    trial: "optuna.Trial",
    name: str,
    bounds: float | int | list[float],
    *,
    digits: int,
) -> float:
    if isinstance(bounds, int | float):
        return round_float(float(bounds), digits)
    if len(bounds) == 1:
        return round_float(float(bounds[0]), digits)
    if len(bounds) != 2:
        raise ValueError(f"{name} bounds must have two values: {bounds}")
    if float(bounds[0]) == float(bounds[1]):
        return round_float(float(bounds[0]), digits)
    return round_float(trial.suggest_float(name, float(bounds[0]), float(bounds[1])), digits)


def suggest_int(trial: "optuna.Trial", name: str, bounds: int | list[int]) -> int:
    if isinstance(bounds, int):
        return bounds
    if len(bounds) == 1:
        return int(bounds[0])
    if len(bounds) != 2:
        raise ValueError(f"{name} bounds must have two values: {bounds}")
    if int(bounds[0]) == int(bounds[1]):
        return int(bounds[0])
    return trial.suggest_int(name, int(bounds[0]), int(bounds[1]))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="build/search/optuna")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--timeout-s", type=float, default=900)
    parser.add_argument("--expected-final-time-s", type=float)
    parser.add_argument("--space", help="optional JSON search-space override")
    parser.add_argument("--storage", help="Optuna storage URL, e.g. sqlite:///study.db")
    parser.add_argument("--study-name", default="battery-dsl")
    args = parser.parse_args()

    summary = optuna_search(
        out_dir=Path(args.out_dir),
        trials=args.trials,
        seed=args.seed,
        timeout_s=args.timeout_s,
        expected_final_time_s=args.expected_final_time_s,
        space_path=args.space,
        storage=args.storage,
        study_name=args.study_name,
    )
    print(json.dumps(summary["best"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
