import type { BatteryIR, ExperimentStep } from "../ir.js";

type PybammTarget = {
  script: string;
  outputVariables: Record<string, string[]>;
};

const parameterKeys = {
  positiveElectrode: {
    thicknessM: "Positive electrode thickness [m]",
    porosity: "Positive electrode porosity",
    particleRadiusM: "Positive particle radius [m]",
    activeMaterialVolumeFraction:
      "Positive electrode active material volume fraction",
  },
  negativeElectrode: {
    thicknessM: "Negative electrode thickness [m]",
    porosity: "Negative electrode porosity",
    particleRadiusM: "Negative particle radius [m]",
    activeMaterialVolumeFraction:
      "Negative electrode active material volume fraction",
  },
  separator: {
    thicknessM: "Separator thickness [m]",
    porosity: "Separator porosity",
  },
  thermal: {
    ambientTemperatureK: "Ambient temperature [K]",
    initialTemperatureK: "Initial temperature [K]",
    heatTransferCoefficientWm2K:
      "Total heat transfer coefficient [W.m-2.K-1]",
  },
} as const;

export function generatePybamm(ir: BatteryIR): PybammTarget {
  const modelConstructor = modelConstructorFor(ir.model.type);
  const options = buildModelOptions(ir);
  const parameterUpdates = buildParameterUpdates(ir);
  const reactionRateMultipliers = buildReactionRateMultipliers(ir);
  const experimentSteps = ir.experiment.steps.map(formatExperimentStep);
  const outputVariables = buildOutputVariables(ir);

  const script = `# Generated from battery DSL.
import argparse
from pathlib import Path

import pandas as pd
import pybamm


OUTPUT_VARIABLES = ${pythonLiteral(outputVariables)}


def pick_variable(solution, candidates):
    for name in candidates:
        try:
            solution[name]
            return name
        except KeyError:
            continue
    return None


def build_simulation():
    model = ${modelConstructor}(options=${pythonLiteral(options)})
    parameter_values = pybamm.ParameterValues(${pythonLiteral(ir.parameterSet)})
    parameter_values.update(${pythonLiteral(parameterUpdates)}, check_already_exists=False)
    apply_reaction_rate_multipliers(parameter_values, ${pythonLiteral(reactionRateMultipliers)})

    base_steps = ${pythonLiteral(experimentSteps)}
    experiment = pybamm.Experiment(
        base_steps * ${ir.experiment.cycles},
    )

    return pybamm.Simulation(
        model,
        parameter_values=parameter_values,
        experiment=experiment,
    )


def apply_reaction_rate_multipliers(parameter_values, multipliers):
    updates = {}
    for parameter_key, multiplier in multipliers.items():
        original = parameter_values[parameter_key]

        def scaled_exchange_current_density(*args, original=original, multiplier=multiplier):
            return multiplier * original(*args)

        updates[parameter_key] = scaled_exchange_current_density

    if updates:
        parameter_values.update(updates, check_already_exists=True)


def solve_and_export(output):
    simulation = build_simulation()
    solution = simulation.solve()

    time = solution["Time [s]"].entries
    data = {"time_s": time}
    selected = {}
    for logical_name, candidates in OUTPUT_VARIABLES.items():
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-o", "--output", default="results/${safeFileName(ir.name)}.csv")
    args = parser.parse_args()
    solve_and_export(Path(args.output))
`;

  return {
    script,
    outputVariables,
  };
}

function modelConstructorFor(type: BatteryIR["model"]["type"]) {
  if (type === "DFN") {
    return "pybamm.lithium_ion.DFN";
  }
  if (type === "SPMe") {
    return "pybamm.lithium_ion.SPMe";
  }
  return "pybamm.lithium_ion.SPM";
}

function buildModelOptions(ir: BatteryIR) {
  const options: Record<string, string> = {
    thermal: ir.model.thermal,
  };

  if (ir.model.degradation.sei !== "none") {
    options.SEI = ir.model.degradation.sei;
  }

  if (ir.model.degradation.lithiumPlating !== "none") {
    options["lithium plating"] = ir.model.degradation.lithiumPlating;
  }

  return options;
}

function buildParameterUpdates(ir: BatteryIR) {
  const updates: Record<string, number> = {};

  addParameterGroup(updates, ir.parameters.positiveElectrode, parameterKeys.positiveElectrode);
  addParameterGroup(updates, ir.parameters.negativeElectrode, parameterKeys.negativeElectrode);
  addParameterGroup(updates, ir.parameters.separator, parameterKeys.separator);
  addParameterGroup(updates, ir.parameters.thermal, parameterKeys.thermal);

  return updates;
}

function buildReactionRateMultipliers(ir: BatteryIR) {
  const multipliers: Record<string, number> = {};
  if (ir.parameters.positiveElectrode?.reactionRateMultiplier !== undefined) {
    multipliers["Positive electrode exchange-current density [A.m-2]"] =
      ir.parameters.positiveElectrode.reactionRateMultiplier;
  }
  if (ir.parameters.negativeElectrode?.reactionRateMultiplier !== undefined) {
    multipliers["Negative electrode exchange-current density [A.m-2]"] =
      ir.parameters.negativeElectrode.reactionRateMultiplier;
  }
  return multipliers;
}

function addParameterGroup<T extends Record<string, number | undefined>>(
  updates: Record<string, number>,
  values: T | undefined,
  keys: Partial<Record<keyof T, string>>,
) {
  if (!values) {
    return;
  }

  for (const [name, value] of Object.entries(values)) {
    if (value === undefined) {
      continue;
    }
    const key = keys[name as keyof T];
    if (key) {
      updates[key] = value;
    }
  }
}

function formatExperimentStep(step: ExperimentStep) {
  switch (step.type) {
    case "charge":
      return `Charge at ${step.rateC}C until ${step.untilVoltageV}V`;
    case "discharge":
      return `Discharge at ${step.rateC}C until ${step.untilVoltageV}V`;
    case "hold":
      return `Hold at ${step.voltageV}V until C/${roundForDsl(1 / step.untilCurrentC)}`;
    case "rest":
      return `Rest for ${step.durationSeconds} seconds`;
  }
}

function buildOutputVariables(ir: BatteryIR) {
  const variables: Record<string, string[]> = {
    negative_solid_lithium_concentration: [
      "Negative particle concentration [mol.m-3]",
      "X-averaged negative particle concentration [mol.m-3]",
    ],
    positive_solid_lithium_concentration: [
      "Positive particle concentration [mol.m-3]",
      "X-averaged positive particle concentration [mol.m-3]",
    ],
    electrolyte_concentration: [
      "Electrolyte concentration [mol.m-3]",
      "X-averaged electrolyte concentration [mol.m-3]",
    ],
    negative_overpotential: [
      "Negative electrode surface overpotential [V]",
      "X-averaged negative electrode surface overpotential [V]",
      "Negative electrode reaction overpotential [V]",
    ],
    positive_overpotential: [
      "Positive electrode surface overpotential [V]",
      "X-averaged positive electrode surface overpotential [V]",
      "Positive electrode reaction overpotential [V]",
    ],
    terminal_voltage: ["Voltage [V]", "Terminal voltage [V]"],
    current: ["Current [A]"],
    capacity: [
      "Discharge capacity [A.h]",
      "Throughput capacity [A.h]",
      "Capacity [A.h]",
    ],
    energy: [
      "Discharge energy [W.h]",
      "Throughput energy [W.h]",
      "Energy [W.h]",
    ],
    heat_generation: [
      "Total heating [W.m-3]",
      "X-averaged total heating [W.m-3]",
      "Volume-averaged total heating [W.m-3]",
    ],
    temperature_k: [
      "Volume-averaged cell temperature [K]",
      "X-averaged cell temperature [K]",
      "Cell temperature [K]",
      "Ambient temperature [K]",
    ],
    temperature_c: [
      "Volume-averaged cell temperature [C]",
      "X-averaged cell temperature [C]",
      "Cell temperature [C]",
    ],
  };

  if (ir.model.degradation.lithiumPlating !== "none") {
    variables.lithium_plating = [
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
    ];
  }

  if (ir.model.degradation.sei !== "none") {
    variables.sei_growth = [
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
    ];
  }

  return variables;
}

function pythonLiteral(value: unknown): string {
  return JSON.stringify(value, null, 4)
    .replace(/\btrue\b/g, "True")
    .replace(/\bfalse\b/g, "False")
    .replace(/\bnull\b/g, "None");
}

function safeFileName(name: string) {
  const safe = name.replace(/[^\w.-]+/g, "_").replace(/^_+|_+$/g, "");
  return safe || "battery";
}

function roundForDsl(value: number) {
  return Number(value.toFixed(8));
}
