import argparse
import json
from pathlib import Path
from typing import Any


MODEL_VALUES = {"SPM", "SPMe", "DFN"}
THERMAL_VALUES = {"等温", "集中定数", "x方向集中定数", "x方向分布"}
SEI_VALUES = {"なし", "一定", "反応律速", "溶媒拡散律速"}
LITHIUM_PLATING_VALUES = {"なし", "可逆", "一部可逆", "不可逆"}


def design_to_dsl(design: dict[str, Any]) -> str:
    validate_design(design)
    positive = design["positive_electrode"]
    negative = design["negative_electrode"]
    thermal = design["thermal"]
    degradation = design["degradation"]
    experiment = design["experiment"]

    return "\n".join(
        [
            f"電池「{design['name']}」を定義する。",
            "",
            f"モデルは{design['model']}。",
            f"基準パラメータは{design['parameter_set']}。",
            "",
            "正極:",
            f"  厚さは{format_number(positive['thickness_um'])}um。",
            f"  空隙率は{format_number(positive['porosity'])}。",
            f"  粒子半径は{format_number(positive['particle_radius_um'])}um。",
            f"  活物質体積分率は{format_number(positive['active_material_volume_fraction'])}。",
            f"  反応速度倍率は{format_number(positive['reaction_rate_multiplier'])}。",
            "",
            "負極:",
            f"  厚さは{format_number(negative['thickness_um'])}um。",
            f"  空隙率は{format_number(negative['porosity'])}。",
            f"  粒子半径は{format_number(negative['particle_radius_um'])}um。",
            f"  活物質体積分率は{format_number(negative['active_material_volume_fraction'])}。",
            f"  反応速度倍率は{format_number(negative['reaction_rate_multiplier'])}。",
            "",
            "セパレータ:",
            f"  厚さは{format_number(design['separator']['thickness_um'])}um。",
            f"  空隙率は{format_number(design['separator']['porosity'])}。",
            "",
            "熱:",
            f"  モデルは{thermal['model']}。",
            f"  周囲温度は{format_number(thermal['ambient_temperature_c'])}C。",
            f"  初期温度は{format_number(thermal['initial_temperature_c'])}C。",
            "",
            "劣化:",
            f"  SEIは{degradation['sei']}。",
            f"  リチウム析出は{degradation['lithium_plating']}。",
            "",
            "実験:",
            (
                f"  {format_number(experiment['charge_rate_c'])}Cで"
                f"{format_number(experiment['charge_voltage_v'])}Vまで充電する。"
            ),
            (
                f"  {format_number(experiment['hold_voltage_v'])}Vで電流がC/"
                f"{format_number(experiment['hold_until_c_divisor'])}になるまで保持する。"
            ),
            f"  {format_number(experiment['rest_hours'])}時間休止する。",
            (
                f"  {format_number(experiment['discharge_rate_c'])}Cで"
                f"{format_number(experiment['discharge_voltage_v'])}Vまで放電する。"
            ),
            f"  これを{int(experiment['cycles'])}回繰り返す。",
            "",
        ]
    )


def validate_design(design: dict[str, Any]) -> None:
    require_string(design, "name")
    require_enum(design, "model", MODEL_VALUES)
    require_identifier(design, "parameter_set")

    validate_electrode(design, "positive_electrode")
    validate_electrode(design, "negative_electrode")
    separator = require_object(design, "separator")
    require_range(separator, "thickness_um", 1, 1000)
    require_range(separator, "porosity", 0.01, 0.9)

    thermal = require_object(design, "thermal")
    require_enum(thermal, "model", THERMAL_VALUES)
    require_range(thermal, "ambient_temperature_c", -20, 80)
    require_range(thermal, "initial_temperature_c", -20, 80)

    degradation = require_object(design, "degradation")
    require_enum(degradation, "sei", SEI_VALUES)
    require_enum(degradation, "lithium_plating", LITHIUM_PLATING_VALUES)

    experiment = require_object(design, "experiment")
    require_range(experiment, "charge_rate_c", 0.01, 5)
    require_range(experiment, "charge_voltage_v", 3.0, 5.0)
    require_range(experiment, "hold_voltage_v", 3.0, 5.0)
    require_range(experiment, "hold_until_c_divisor", 2, 1000)
    require_range(experiment, "rest_hours", 0, 24)
    require_range(experiment, "discharge_rate_c", 0.01, 5)
    require_range(experiment, "discharge_voltage_v", 1.5, 4.0)
    require_integer_range(experiment, "cycles", 1, 10000)


def validate_electrode(design: dict[str, Any], key: str) -> None:
    electrode = require_object(design, key)
    require_range(electrode, "thickness_um", 1, 1000)
    require_range(electrode, "porosity", 0.01, 0.9)
    require_range(electrode, "particle_radius_um", 0.1, 100)
    require_range(electrode, "active_material_volume_fraction", 0.01, 0.95)
    require_range(electrode, "reaction_rate_multiplier", 0.01, 100)


def require_object(value: dict[str, Any], key: str) -> dict[str, Any]:
    item = value.get(key)
    if not isinstance(item, dict):
        raise ValueError(f"{key} must be an object")
    return item


def require_string(value: dict[str, Any], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item.strip():
        raise ValueError(f"{key} must be a non-empty string")
    if "」" in item:
        raise ValueError(f"{key} cannot contain 」")
    return item


def require_identifier(value: dict[str, Any], key: str) -> str:
    item = require_string(value, key)
    if not item.replace("_", "").isalnum() or not item.isascii():
        raise ValueError(f"{key} must contain only ASCII letters, digits, and underscores")
    return item


def require_enum(value: dict[str, Any], key: str, allowed: set[str]) -> str:
    item = require_string(value, key)
    if item not in allowed:
        raise ValueError(f"{key} must be one of {sorted(allowed)}")
    return item


def require_range(value: dict[str, Any], key: str, minimum: float, maximum: float) -> float:
    item = value.get(key)
    if not isinstance(item, int | float):
        raise ValueError(f"{key} must be a number")
    numeric = float(item)
    if not minimum <= numeric <= maximum:
        raise ValueError(f"{key} must be between {minimum} and {maximum}")
    return numeric


def require_integer_range(value: dict[str, Any], key: str, minimum: int, maximum: int) -> int:
    item = value.get(key)
    if not isinstance(item, int):
        raise ValueError(f"{key} must be an integer")
    if not minimum <= item <= maximum:
        raise ValueError(f"{key} must be between {minimum} and {maximum}")
    return item


def format_number(value: int | float) -> str:
    return f"{float(value):.10g}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--design", default="designs/sample.design.json")
    parser.add_argument("--out", default="build/sample.from-design.bry")
    args = parser.parse_args()

    design_path = Path(args.design)
    with design_path.open(encoding="utf8") as design_file:
        design = json.load(design_file)

    dsl = design_to_dsl(design)
    output_path = Path(args.out)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dsl, encoding="utf8")
    print(f"wrote {output_path}")


if __name__ == "__main__":
    main()
