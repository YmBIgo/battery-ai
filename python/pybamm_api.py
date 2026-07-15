import argparse
import json
from pathlib import Path

try:
    import pandas as pd
    import pybamm
except ModuleNotFoundError as error:
    missing = error.name or "required Python package"
    raise SystemExit(
        f"{missing} is not installed. Run: python -m pip install pybamm pandas"
    ) from None


PARAMETER_KEYS = {
    "positiveElectrode": {
        "thicknessM": "Positive electrode thickness [m]",
        "porosity": "Positive electrode porosity",
        "particleRadiusM": "Positive particle radius [m]",
        "activeMaterialVolumeFraction": "Positive electrode active material volume fraction",
    },
    "negativeElectrode": {
        "thicknessM": "Negative electrode thickness [m]",
        "porosity": "Negative electrode porosity",
        "particleRadiusM": "Negative particle radius [m]",
        "activeMaterialVolumeFraction": "Negative electrode active material volume fraction",
    },
    "separator": {
        "thicknessM": "Separator thickness [m]",
        "porosity": "Separator porosity",
    },
    "thermal": {
        "ambientTemperatureK": "Ambient temperature [K]",
        "initialTemperatureK": "Initial temperature [K]",
        "heatTransferCoefficientWm2K": "Total heat transfer coefficient [W.m-2.K-1]",
    },
}

REACTION_RATE_PARAMETER_KEYS = {
    "positiveElectrode": "Positive electrode exchange-current density [A.m-2]",
    "negativeElectrode": "Negative electrode exchange-current density [A.m-2]",
}

LITHIUM_PLATING_PARAMETER_KEYS = [
    "Exchange-current density for stripping [A.m-2]",
    "Exchange-current density for plating [A.m-2]",
    "Lithium plating transfer coefficient",
]


def model_constructor(model_type):
    if model_type == "DFN":
        return pybamm.lithium_ion.DFN
    if model_type == "SPMe":
        return pybamm.lithium_ion.SPMe
    return pybamm.lithium_ion.SPM


def build_model_options(ir):
    degradation = ir["model"]["degradation"]
    options = {"thermal": ir["model"]["thermal"]}

    if degradation["sei"] != "none":
        options["SEI"] = degradation["sei"]

    if degradation["lithiumPlating"] != "none":
        options["lithium plating"] = degradation["lithiumPlating"]

    return options


def build_parameter_updates(ir):
    updates = {}
    parameters = ir.get("parameters", {})

    for group_name, keys in PARAMETER_KEYS.items():
        values = parameters.get(group_name) or {}
        for name, value in values.items():
            if value is not None and name in keys:
                updates[keys[name]] = value

    return updates


def build_reaction_rate_multipliers(ir):
    multipliers = {}
    parameters = ir.get("parameters", {})
    for group_name, parameter_key in REACTION_RATE_PARAMETER_KEYS.items():
        value = (parameters.get(group_name) or {}).get("reactionRateMultiplier")
        if value is not None:
            multipliers[parameter_key] = float(value)
    return multipliers


def apply_reaction_rate_multipliers(parameter_values, multipliers):
    updates = {}
    for parameter_key, multiplier in multipliers.items():
        original = parameter_values[parameter_key]

        def scaled_exchange_current_density(*args, original=original, multiplier=multiplier):
            return multiplier * original(*args)

        updates[parameter_key] = scaled_exchange_current_density

    if updates:
        parameter_values.update(updates, check_already_exists=True)


def format_experiment_step(step):
    step_type = step["type"]
    if step_type == "charge":
        return f"Charge at {step['rateC']}C until {step['untilVoltageV']}V"
    if step_type == "discharge":
        return f"Discharge at {step['rateC']}C until {step['untilVoltageV']}V"
    if step_type == "hold":
        return f"Hold at {step['voltageV']}V until C/{round(1 / step['untilCurrentC'], 8)}"
    if step_type == "rest":
        return f"Rest for {step['durationSeconds']} seconds"

    raise ValueError(f"unknown experiment step type: {step_type}")


def build_output_variables(ir):
    variables = {
        "negative_solid_lithium_concentration": [
            "Negative particle concentration [mol.m-3]",
            "X-averaged negative particle concentration [mol.m-3]",
        ],
        "positive_solid_lithium_concentration": [
            "Positive particle concentration [mol.m-3]",
            "X-averaged positive particle concentration [mol.m-3]",
        ],
        "electrolyte_concentration": [
            "Electrolyte concentration [mol.m-3]",
            "X-averaged electrolyte concentration [mol.m-3]",
        ],
        "negative_overpotential": [
            "Negative electrode surface overpotential [V]",
            "X-averaged negative electrode surface overpotential [V]",
            "Negative electrode reaction overpotential [V]",
        ],
        "positive_overpotential": [
            "Positive electrode surface overpotential [V]",
            "X-averaged positive electrode surface overpotential [V]",
            "Positive electrode reaction overpotential [V]",
        ],
        "terminal_voltage": ["Voltage [V]", "Terminal voltage [V]"],
        "current": ["Current [A]"],
        "capacity": [
            "Discharge capacity [A.h]",
            "Throughput capacity [A.h]",
            "Capacity [A.h]",
        ],
        "energy": [
            "Discharge energy [W.h]",
            "Throughput energy [W.h]",
            "Energy [W.h]",
        ],
        "heat_generation": [
            "Total heating [W.m-3]",
            "X-averaged total heating [W.m-3]",
            "Volume-averaged total heating [W.m-3]",
        ],
        "temperature_k": [
            "Volume-averaged cell temperature [K]",
            "X-averaged cell temperature [K]",
            "Cell temperature [K]",
            "Ambient temperature [K]",
        ],
        "temperature_c": [
            "Volume-averaged cell temperature [C]",
            "X-averaged cell temperature [C]",
            "Cell temperature [C]",
        ],
    }

    degradation = ir["model"]["degradation"]
    if degradation["lithiumPlating"] != "none":
        variables["lithium_plating"] = [
            "Lithium plating concentration [mol.m-3]",
            "X-averaged lithium plating concentration [mol.m-3]",
            "Negative lithium plating concentration [mol.m-3]",
            "X-averaged negative lithium plating concentration [mol.m-3]",
            "Volume-averaged negative lithium plating concentration [mol.m-3]",
            "Negative lithium plating thickness [m]",
            "X-averaged negative lithium plating thickness [m]",
            "Volume-averaged negative lithium plating thickness [m]",
            "Loss of lithium to lithium plating [mol]",
            "Loss of lithium to negative lithium plating [mol]",
            "Loss of capacity to lithium plating [A.h]",
            "Loss of capacity to negative lithium plating [A.h]",
        ]

    if degradation["sei"] != "none":
        variables["sei_growth"] = [
            "SEI thickness [m]",
            "X-averaged SEI thickness [m]",
            "Negative SEI thickness [m]",
            "X-averaged negative SEI thickness [m]",
            "Volume-averaged negative SEI thickness [m]",
            "Negative SEI concentration [mol.m-3]",
            "X-averaged negative SEI concentration [mol.m-3]",
            "Volume-averaged negative SEI concentration [mol.m-3]",
            "Loss of lithium to SEI [mol]",
            "Loss of lithium to negative SEI [mol]",
            "Loss of capacity to SEI [A.h]",
            "Loss of capacity to negative SEI [A.h]",
        ]

    return variables


def pick_variable(solution, candidates):
    for name in candidates:
        try:
            solution[name]
            return name
        except KeyError:
            continue
    return None


def build_simulation(ir):
    constructor = model_constructor(ir["model"]["type"])
    model = constructor(options=build_model_options(ir))
    parameter_values = pybamm.ParameterValues(ir["parameterSet"])
    validate_parameter_values(ir, parameter_values)
    parameter_values.update(build_parameter_updates(ir), check_already_exists=False)
    apply_reaction_rate_multipliers(
        parameter_values,
        build_reaction_rate_multipliers(ir),
    )

    base_steps = [format_experiment_step(step) for step in ir["experiment"]["steps"]]
    experiment = pybamm.Experiment(base_steps * ir["experiment"]["cycles"])

    return pybamm.Simulation(
        model,
        parameter_values=parameter_values,
        experiment=experiment,
    )


def validate_parameter_values(ir, parameter_values):
    if ir["model"]["degradation"]["lithiumPlating"] == "none":
        return

    missing = [
        key for key in LITHIUM_PLATING_PARAMETER_KEYS if key not in parameter_values
    ]
    if not missing:
        return

    raise SystemExit(
        "The selected parameter set does not support lithium plating. "
        f"parameterSet={ir['parameterSet']}, missing={missing}. "
        "Use a degradation-capable set such as OKane2022, or disable lithium plating."
    )


def solve_and_export(ir, output):
    simulation = build_simulation(ir)
    solution = simulation.solve()

    time = solution["Time [s]"].entries
    data = {"time_s": time}
    selected = {}

    for logical_name, candidates in build_output_variables(ir).items():
        variable_name = pick_variable(solution, candidates)
        selected[logical_name] = variable_name
        if variable_name is None:
            continue

        values = solution[variable_name].entries
        if values.ndim == 1:
            data[logical_name] = values
        elif values.shape[-1] == len(time):
            data[logical_name] = values.reshape(-1, values.shape[-1]).mean(axis=0)
        elif values.shape[0] == len(time):
            data[logical_name] = values.reshape(values.shape[0], -1).mean(axis=1)
        else:
            print(f"  {logical_name}: skipped shape {values.shape}")

    output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(data).to_csv(output, index=False)
    print(f"wrote {output}")
    print("selected variables:")
    for logical_name, variable_name in selected.items():
        print(f"  {logical_name}: {variable_name or 'not available'}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ir", required=True, type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args()

    with args.ir.open(encoding="utf8") as ir_file:
        ir = json.load(ir_file)

    solve_and_export(ir, args.output)


if __name__ == "__main__":
    main()
