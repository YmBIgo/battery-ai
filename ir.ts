export type BatteryModelType = "SPM" | "SPMe" | "DFN";

export type ThermalModelType = "isothermal" | "lumped" | "x-lumped" | "x-full";

export type SeiModelType =
  | "none"
  | "constant"
  | "reaction-limited"
  | "solvent-diffusion limited";

export type LithiumPlatingModelType =
  | "none"
  | "reversible"
  | "partially reversible"
  | "irreversible";

export type ElectrodeParameters = {
  thicknessM?: number;
  porosity?: number;
  particleRadiusM?: number;
  activeMaterialVolumeFraction?: number;
  reactionRateMultiplier?: number;
};

export type SeparatorParameters = {
  thicknessM?: number;
  porosity?: number;
};

export type ExperimentStep =
  | {
      type: "charge";
      rateC: number;
      untilVoltageV: number;
    }
  | {
      type: "discharge";
      rateC: number;
      untilVoltageV: number;
    }
  | {
      type: "hold";
      voltageV: number;
      untilCurrentC: number;
    }
  | {
      type: "rest";
      durationSeconds: number;
    };

export type BatteryIR = {
  version: string;
  name: string;

  model: {
    type: BatteryModelType;
    thermal: ThermalModelType;
    degradation: {
      sei: SeiModelType;
      lithiumPlating: LithiumPlatingModelType;
    };
  };

  parameterSet: string;

  parameters: {
    positiveElectrode?: ElectrodeParameters;
    negativeElectrode?: ElectrodeParameters;
    separator?: SeparatorParameters;
    thermal?: {
      ambientTemperatureK?: number;
      initialTemperatureK?: number;
      heatTransferCoefficientWm2K?: number;
    };
  };

  experiment: {
    cycles: number;
    steps: ExperimentStep[];
  };
};

export type BatteryAst = {
  version: string;
  statements: AstStatement[];
};

export type AstStatement =
  | { kind: "cellName"; value: string }
  | { kind: "model"; value: BatteryModelType }
  | { kind: "parameterSet"; value: string }
  | {
      kind: "parameter";
      target: "positive" | "negative" | "separator" | "thermal";
      name:
        | "thickness"
        | "porosity"
        | "particleRadius"
        | "activeMaterialVolumeFraction"
        | "reactionRateMultiplier"
        | "ambientTemperature"
        | "initialTemperature"
        | "heatTransferCoefficient";
      value: number;
      unit?: string;
    }
  | { kind: "thermalModel"; value: ThermalModelType }
  | { kind: "sei"; value: SeiModelType }
  | { kind: "lithiumPlating"; value: LithiumPlatingModelType }
  | { kind: "experimentStep"; value: ExperimentStep }
  | { kind: "experimentCycles"; value: number };

export function buildIR(ast: BatteryAst): BatteryIR {
  const ir: BatteryIR = {
    version: ast.version,
    name: "battery",
    model: {
      type: "DFN",
      thermal: "isothermal",
      degradation: {
        sei: "none",
        lithiumPlating: "none",
      },
    },
    parameterSet: "Chen2020",
    parameters: {},
    experiment: {
      cycles: 1,
      steps: [],
    },
  };

  for (const statement of ast.statements) {
    switch (statement.kind) {
      case "cellName":
        ir.name = statement.value;
        break;
      case "model":
        ir.model.type = statement.value;
        break;
      case "parameterSet":
        ir.parameterSet = statement.value;
        break;
      case "thermalModel":
        ir.model.thermal = statement.value;
        break;
      case "sei":
        ir.model.degradation.sei = statement.value;
        break;
      case "lithiumPlating":
        ir.model.degradation.lithiumPlating = statement.value;
        break;
      case "experimentStep":
        ir.experiment.steps.push(statement.value);
        break;
      case "experimentCycles":
        ir.experiment.cycles = statement.value;
        break;
      case "parameter":
        applyParameter(ir, statement);
        break;
    }
  }

  validateIR(ir);
  return ir;
}

function applyParameter(
  ir: BatteryIR,
  statement: Extract<AstStatement, { kind: "parameter" }>,
) {
  if (statement.target === "thermal") {
    ir.parameters.thermal ??= {};
    if (statement.name === "ambientTemperature") {
      ir.parameters.thermal.ambientTemperatureK = statement.value;
    } else if (statement.name === "initialTemperature") {
      ir.parameters.thermal.initialTemperatureK = statement.value;
    } else if (statement.name === "heatTransferCoefficient") {
      ir.parameters.thermal.heatTransferCoefficientWm2K = statement.value;
    }
    return;
  }

  if (statement.target === "separator") {
    ir.parameters.separator ??= {};
    if (statement.name === "thickness") {
      ir.parameters.separator.thicknessM = statement.value;
    } else if (statement.name === "porosity") {
      ir.parameters.separator.porosity = statement.value;
    }
    return;
  }

  const electrode =
    statement.target === "positive" ? "positiveElectrode" : "negativeElectrode";
  ir.parameters[electrode] ??= {};
  const target = ir.parameters[electrode];

  if (statement.name === "thickness") {
    target.thicknessM = statement.value;
  } else if (statement.name === "porosity") {
    target.porosity = statement.value;
  } else if (statement.name === "particleRadius") {
    target.particleRadiusM = statement.value;
  } else if (statement.name === "activeMaterialVolumeFraction") {
    target.activeMaterialVolumeFraction = statement.value;
  } else if (statement.name === "reactionRateMultiplier") {
    target.reactionRateMultiplier = statement.value;
  }
}

function validateIR(ir: BatteryIR) {
  if (ir.experiment.steps.length === 0) {
    throw new Error("実験ステップがありません。");
  }

  if (ir.model.type === "SPM" && ir.model.degradation.lithiumPlating !== "none") {
    throw new Error("リチウム析出を計算する場合はSPMeまたはDFNを指定してください。");
  }

  for (const step of ir.experiment.steps) {
    if (
      (step.type === "charge" || step.type === "discharge") &&
      step.rateC <= 0
    ) {
      throw new Error("充放電レートは0より大きい値にしてください。");
    }
  }
}
