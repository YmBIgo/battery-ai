import argparse
import json
import random
from pathlib import Path
from typing import Any

from design_to_dsl import design_to_dsl, validate_design


DEFAULT_SPACE: dict[str, Any] = {
    "model": ["DFN", "SPMe"],
    "parameter_set": ["OKane2022"],
    "positive_electrode": {
        "thickness_um": [50, 110],
        "porosity": [0.24, 0.42],
        "particle_radius_um": [3, 10],
        "active_material_volume_fraction": [0.5, 0.75],
        "reaction_rate_multiplier": [0.5, 1.0, 1.5, 2.0],
    },
    "negative_electrode": {
        "thickness_um": [60, 140],
        "porosity": [0.24, 0.42],
        "particle_radius_um": [3, 12],
        "active_material_volume_fraction": [0.5, 0.75],
        "reaction_rate_multiplier": [0.5, 1.0, 1.5, 2.0],
    },
    "separator": {
        "thickness_um": [12, 30],
        "porosity": [0.35, 0.55],
    },
    "thermal": {
        "model": "集中定数",
        "ambient_temperature_c": 25,
        "initial_temperature_c": 25,
    },
    "degradation": {
        "sei": ["溶媒拡散律速"],
        "lithium_plating": ["一部可逆", "可逆", "不可逆"],
    },
    "experiment": {
        "charge_rate_c": 2,
        "charge_voltage_v": 4.2,
        "hold_voltage_v": 4.2,
        "hold_until_c_divisor": 50,
        "rest_hours": 0.0833,
        "discharge_rate_c": 2,
        "discharge_voltage_v": 2.5,
        "cycles": 100,
    },
}


def sample_design(
    rng: random.Random,
    *,
    name: str,
    space: dict[str, Any] | None = None,
) -> dict[str, Any]:
    space = space or DEFAULT_SPACE
    ambient_temperature_c = round_float(
        sample_float(rng, space["thermal"]["ambient_temperature_c"]),
        2,
    )
    charge_voltage_v = round_float(
        sample_float(rng, space["experiment"]["charge_voltage_v"]),
        3,
    )

    design = {
        "name": name,
        "model": sample_choice(rng, space["model"]),
        "parameter_set": sample_choice(rng, space["parameter_set"]),
        "positive_electrode": sample_electrode(rng, space["positive_electrode"]),
        "negative_electrode": sample_electrode(rng, space["negative_electrode"]),
        "separator": sample_separator(rng, space["separator"]),
        "thermal": {
            "model": sample_choice(rng, space["thermal"]["model"]),
            "ambient_temperature_c": ambient_temperature_c,
            "initial_temperature_c": ambient_temperature_c,
        },
        "degradation": {
            "sei": sample_choice(rng, space["degradation"]["sei"]),
            "lithium_plating": sample_choice(
                rng,
                space["degradation"]["lithium_plating"],
            ),
        },
        "experiment": {
            "charge_rate_c": round_float(
                sample_float(rng, space["experiment"]["charge_rate_c"]),
                3,
            ),
            "charge_voltage_v": charge_voltage_v,
            "hold_voltage_v": charge_voltage_v,
            "hold_until_c_divisor": sample_int(
                rng,
                space["experiment"]["hold_until_c_divisor"],
            ),
            "rest_hours": round_float(
                sample_float(rng, space["experiment"]["rest_hours"]),
                3,
            ),
            "discharge_rate_c": round_float(
                sample_float(rng, space["experiment"]["discharge_rate_c"]),
                3,
            ),
            "discharge_voltage_v": round_float(
                sample_float(rng, space["experiment"]["discharge_voltage_v"]),
                3,
            ),
            "cycles": sample_int(rng, space["experiment"]["cycles"]),
        },
    }

    validate_cross_constraints(design)
    validate_design(design)
    return design


def sample_electrode(rng: random.Random, space: dict[str, list[float]]) -> dict[str, float]:
    return {
        "thickness_um": round_float(sample_float(rng, space["thickness_um"]), 3),
        "porosity": round_float(sample_float(rng, space["porosity"]), 4),
        "particle_radius_um": round_float(
            sample_float(rng, space["particle_radius_um"]),
            3,
        ),
        "active_material_volume_fraction": round_float(
            sample_float(rng, space["active_material_volume_fraction"]),
            4,
        ),
        "reaction_rate_multiplier": float(
            sample_choice(rng, space["reaction_rate_multiplier"])
        ),
    }


def sample_separator(rng: random.Random, space: dict[str, list[float]]) -> dict[str, float]:
    return {
        "thickness_um": round_float(sample_float(rng, space["thickness_um"]), 3),
        "porosity": round_float(sample_float(rng, space["porosity"]), 4),
    }


def validate_cross_constraints(design: dict[str, Any]) -> None:
    experiment = design["experiment"]
    if experiment["discharge_voltage_v"] >= experiment["charge_voltage_v"]:
        raise ValueError("discharge_voltage_v must be lower than charge_voltage_v")

    degradation = design["degradation"]
    if design["model"] == "SPM" and degradation["lithium_plating"] != "なし":
        raise ValueError("SPM cannot be used with lithium plating")

    if degradation["lithium_plating"] != "なし" and design["parameter_set"] != "OKane2022":
        raise ValueError("lithium plating requires OKane2022 in the default generator")


def sample_choice(rng: random.Random, values: Any) -> Any:
    if not isinstance(values, list):
        return values
    if not values:
        raise ValueError("choice list must not be empty")
    return rng.choice(values)


def sample_float(rng: random.Random, bounds: float | int | list[float]) -> float:
    if isinstance(bounds, int | float):
        return float(bounds)
    if len(bounds) == 1:
        return float(bounds[0])
    if len(bounds) != 2:
        raise ValueError(f"float bounds must have two values: {bounds}")
    minimum, maximum = bounds
    if minimum > maximum:
        raise ValueError(f"invalid bounds: {bounds}")
    return rng.uniform(float(minimum), float(maximum))


def sample_int(rng: random.Random, bounds: int | list[int]) -> int:
    if isinstance(bounds, int):
        return bounds
    if len(bounds) == 1:
        return int(bounds[0])
    if len(bounds) != 2:
        raise ValueError(f"integer bounds must have two values: {bounds}")
    minimum, maximum = bounds
    if minimum > maximum:
        raise ValueError(f"invalid bounds: {bounds}")
    return rng.randint(int(minimum), int(maximum))


def round_float(value: float, digits: int) -> float:
    return round(float(value), digits)


def read_space(path: str | None) -> dict[str, Any]:
    if not path:
        return DEFAULT_SPACE
    with Path(path).open(encoding="utf8") as space_file:
        return json.load(space_file)


def write_design_pair(design: dict[str, Any], output_dir: Path, stem: str) -> None:
    design_path = output_dir / f"{stem}.design.json"
    dsl_path = output_dir / f"{stem}.bry"
    design_path.write_text(
        f"{json.dumps(design, ensure_ascii=False, indent=2)}\n",
        encoding="utf8",
    )
    dsl_path.write_text(design_to_dsl(design), encoding="utf8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="build/generated-designs")
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--space", help="optional JSON search-space override")
    parser.add_argument("--prefix", default="design")
    args = parser.parse_args()

    if args.count < 1:
        raise ValueError("--count must be 1 or greater")

    rng = random.Random(args.seed)
    space = read_space(args.space)
    output_dir = Path(args.out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = []
    for index in range(args.count):
        stem = f"{args.prefix}_{index:04d}"
        design = sample_design(rng, name=f"候補セル{index:04d}", space=space)
        write_design_pair(design, output_dir, stem)
        manifest.append(
            {
                "name": design["name"],
                "design": str(output_dir / f"{stem}.design.json"),
                "dsl": str(output_dir / f"{stem}.bry"),
            }
        )

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        f"{json.dumps(manifest, ensure_ascii=False, indent=2)}\n",
        encoding="utf8",
    )
    print(f"wrote {len(manifest)} designs to {output_dir}")


if __name__ == "__main__":
    main()
