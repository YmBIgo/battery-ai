{
  function celsiusToKelvin(value) {
    return Number(value) + 273.15;
  }

  function toLengthM(value, unit) {
    const units = {
      um: 1e-6,
      mm: 1e-3,
      m: 1,
    };

    if (!(unit in units)) {
      throw new Error(`未対応の長さ単位です: ${unit}`);
    }

    return Number(value) * units[unit];
  }

  function seconds(value, unit) {
    const units = {
      秒: 1,
      分: 60,
      時間: 3600,
    };
    return Number(value) * units[unit];
  }
}

Document
  = _ statements:Statement* {
      return {
        version: "1.0",
        statements: statements.flat(),
      };
    }

Statement
  = CellStatement
  / ModelStatement
  / BaseParameterStatement
  / PositiveSection
  / NegativeSection
  / SeparatorSection
  / ThermalSection
  / DegradationSection
  / ExperimentSection

CellStatement
  = "電池「" name:QuotedName "」を定義する。" _ {
      return { kind: "cellName", value: name };
    }

ModelStatement
  = "モデルは" model:ModelType "。" _ {
      return { kind: "model", value: model };
    }

BaseParameterStatement
  = "基準パラメータは" name:Identifier "。" _ {
      return { kind: "parameterSet", value: name };
    }

PositiveSection
  = "正極:" _ statements:ElectrodeParameter* {
      return statements.map((statement) => ({ ...statement, target: "positive" }));
    }

NegativeSection
  = "負極:" _ statements:ElectrodeParameter* {
      return statements.map((statement) => ({ ...statement, target: "negative" }));
    }

ElectrodeParameter
  = ThicknessStatement
  / PorosityStatement
  / ParticleRadiusStatement
  / ActiveMaterialVolumeFractionStatement
  / ReactionRateMultiplierStatement

ThicknessStatement
  = "厚さは" value:Number unit:LengthUnit "。" _ {
      return {
        kind: "parameter",
        name: "thickness",
        value: toLengthM(value, unit),
        unit: "m",
      };
    }

PorosityStatement
  = "空隙率は" value:Number "。" _ {
      return {
        kind: "parameter",
        name: "porosity",
        value: Number(value),
      };
    }

ParticleRadiusStatement
  = "粒子半径は" value:Number unit:LengthUnit "。" _ {
      return {
        kind: "parameter",
        name: "particleRadius",
        value: toLengthM(value, unit),
        unit: "m",
      };
    }

ActiveMaterialVolumeFractionStatement
  = "活物質体積分率は" value:Number "。" _ {
      return {
        kind: "parameter",
        name: "activeMaterialVolumeFraction",
        value: Number(value),
      };
    }

ReactionRateMultiplierStatement
  = "反応速度倍率は" value:Number "。" _ {
      return {
        kind: "parameter",
        name: "reactionRateMultiplier",
        value: Number(value),
      };
    }

SeparatorSection
  = "セパレータ:" _ statements:SeparatorParameter* {
      return statements.map((statement) => ({ ...statement, target: "separator" }));
    }

SeparatorParameter
  = SeparatorThicknessStatement
  / SeparatorPorosityStatement

SeparatorThicknessStatement
  = "厚さは" value:Number unit:LengthUnit "。" _ {
      return {
        kind: "parameter",
        name: "thickness",
        value: toLengthM(value, unit),
        unit: "m",
      };
    }

SeparatorPorosityStatement
  = "空隙率は" value:Number "。" _ {
      return {
        kind: "parameter",
        name: "porosity",
        value: Number(value),
      };
    }

ThermalSection
  = "熱:" _ statements:ThermalStatement* {
      return statements;
    }

ThermalStatement
  = ThermalModelStatement
  / AmbientTemperatureStatement
  / InitialTemperatureStatement
  / HeatTransferStatement

ThermalModelStatement
  = "モデルは" model:ThermalModel "。" _ {
      return { kind: "thermalModel", value: model };
    }

AmbientTemperatureStatement
  = "周囲温度は" value:Number "C。" _ {
      return {
        kind: "parameter",
        target: "thermal",
        name: "ambientTemperature",
        value: celsiusToKelvin(value),
        unit: "K",
      };
    }

InitialTemperatureStatement
  = "初期温度は" value:Number "C。" _ {
      return {
        kind: "parameter",
        target: "thermal",
        name: "initialTemperature",
        value: celsiusToKelvin(value),
        unit: "K",
      };
    }

HeatTransferStatement
  = "熱伝達率は" value:Number "W/m2K。" _ {
      return {
        kind: "parameter",
        target: "thermal",
        name: "heatTransferCoefficient",
        value: Number(value),
        unit: "W.m-2.K-1",
      };
    }

DegradationSection
  = "劣化:" _ statements:DegradationStatement* {
      return statements;
    }

DegradationStatement
  = SeiStatement
  / LithiumPlatingStatement

SeiStatement
  = "SEIは" model:SeiModel "。" _ {
      return { kind: "sei", value: model };
    }

LithiumPlatingStatement
  = "リチウム析出は" model:LithiumPlatingModel "。" _ {
      return { kind: "lithiumPlating", value: model };
    }

ExperimentSection
  = "実験:" _ statements:ExperimentStatement* {
      return statements;
    }

ExperimentStatement
  = ChargeStep
  / DischargeStep
  / HoldStep
  / RestStep
  / CycleStatement

ChargeStep
  = rate:Number "Cで" voltage:Number "Vまで充電する。" _ {
      return {
        kind: "experimentStep",
        value: { type: "charge", rateC: Number(rate), untilVoltageV: Number(voltage) },
      };
    }

DischargeStep
  = rate:Number "Cで" voltage:Number "Vまで放電する。" _ {
      return {
        kind: "experimentStep",
        value: { type: "discharge", rateC: Number(rate), untilVoltageV: Number(voltage) },
      };
    }

HoldStep
  = voltage:Number "Vで電流がC/" divisor:Number "になるまで保持する。" _ {
      return {
        kind: "experimentStep",
        value: { type: "hold", voltageV: Number(voltage), untilCurrentC: 1 / Number(divisor) },
      };
    }

RestStep
  = value:Number unit:DurationUnit "休止する。" _ {
      return {
        kind: "experimentStep",
        value: { type: "rest", durationSeconds: seconds(value, unit) },
      };
    }

CycleStatement
  = "これを" count:Integer "回繰り返す。" _ {
      return { kind: "experimentCycles", value: Number(count) };
    }

ModelType
  = "SPMe" { return "SPMe"; }
  / "DFN" { return "DFN"; }
  / "SPM" { return "SPM"; }

ThermalModel
  = "等温" { return "isothermal"; }
  / "集中定数" { return "lumped"; }
  / "x方向集中定数" { return "x-lumped"; }
  / "x方向分布" { return "x-full"; }

SeiModel
  = "なし" { return "none"; }
  / "一定" { return "constant"; }
  / "反応律速" { return "reaction-limited"; }
  / "溶媒拡散律速" { return "solvent-diffusion limited"; }

LithiumPlatingModel
  = "なし" { return "none"; }
  / "可逆" { return "reversible"; }
  / "一部可逆" { return "partially reversible"; }
  / "不可逆" { return "irreversible"; }

LengthUnit
  = "um" / "mm" / "m"

DurationUnit
  = "時間" / "分" / "秒"

Identifier
  = chars:[a-zA-Z0-9_]+ { return chars.join(""); }

QuotedName
  = chars:[^」]+ { return chars.join(""); }

Integer
  = digits:[0-9]+ { return digits.join(""); }

Number
  = digits:[0-9]+ ("." [0-9]+)? {
      return text();
    }

_ = [ \t\r\n]*
