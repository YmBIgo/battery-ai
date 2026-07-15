import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import pandas as pd
except ModuleNotFoundError:
    raise SystemExit("pandas is not installed. Run: python -m pip install pandas") from None


OBSERVATION_COLUMNS = [
    "negative_solid_lithium_concentration",
    "positive_solid_lithium_concentration",
    "electrolyte_concentration",
    "negative_overpotential",
    "positive_overpotential",
    "terminal_voltage",
    "heat_generation",
    "lithium_plating",
    "sei_growth",
]

REQUIRED_COLUMNS = ["time_s", *OBSERVATION_COLUMNS]


@dataclass(frozen=True)
class RewardWeights:
    time_per_hour: float = 0.01
    voltage_violation: float = 100.0
    sei_growth: float = 1.0e9
    lithium_plating: float = 1.0
    heat_generation: float = 1.0e-5
    overpotential: float = 0.1


class FixedBatteryDslEnv:
    """Replay-based RL environment for one fixed battery DSL run.

    This is intentionally a small Gym-like API instead of a Gymnasium dependency.
    At this stage actions are accepted and recorded, but the trace comes from the
    fixed CSV. The next step is to connect actions to PyBaMM step generation.
    """

    def __init__(
        self,
        dsl_path: str | Path,
        ir_path: str | Path,
        csv_path: str | Path,
        *,
        stride: int = 1,
        min_voltage: float = 2.5,
        max_voltage: float = 4.2,
        reward_weights: RewardWeights | None = None,
    ):
        self.dsl_path = Path(dsl_path)
        self.ir_path = Path(ir_path)
        self.csv_path = Path(csv_path)
        self.stride = stride
        self.min_voltage = min_voltage
        self.max_voltage = max_voltage
        self.reward_weights = reward_weights or RewardWeights()

        if self.stride < 1:
            raise ValueError("stride must be 1 or greater")

        self.dsl_source = self.dsl_path.read_text(encoding="utf8")
        with self.ir_path.open(encoding="utf8") as ir_file:
            self.ir = json.load(ir_file)

        self.trace = pd.read_csv(self.csv_path)
        self._validate_trace()
        self._index = 0
        self._done = False

    @property
    def action_space(self) -> dict[str, Any]:
        return {
            "type": "discrete",
            "values": ["noop"],
            "note": "Actions are recorded but ignored until PyBaMM step control is implemented.",
        }

    @property
    def observation_space(self) -> dict[str, Any]:
        return {
            "type": "dict",
            "columns": OBSERVATION_COLUMNS,
            "units": {
                "negative_solid_lithium_concentration": "mol.m-3",
                "positive_solid_lithium_concentration": "mol.m-3",
                "electrolyte_concentration": "mol.m-3",
                "negative_overpotential": "V",
                "positive_overpotential": "V",
                "terminal_voltage": "V",
                "heat_generation": "W.m-3",
                "lithium_plating": "mol.m-3",
                "sei_growth": "m",
            },
        }

    def reset(self) -> tuple[dict[str, float], dict[str, Any]]:
        self._index = 0
        self._done = False
        return self._observation(), self._info(action=None, reward_terms={})

    def step(self, action: Any) -> tuple[dict[str, float], float, bool, dict[str, Any]]:
        if self._done:
            raise RuntimeError("step() was called after the episode finished. Call reset().")

        previous_index = self._index
        self._index = min(self._index + self.stride, len(self.trace) - 1)
        self._done = self._index == len(self.trace) - 1

        reward, reward_terms = self._reward(previous_index, self._index)
        return self._observation(), reward, self._done, self._info(action, reward_terms)

    def summary(self) -> dict[str, Any]:
        return {
            "dsl": str(self.dsl_path),
            "ir": str(self.ir_path),
            "csv": str(self.csv_path),
            "cell": self.ir["name"],
            "model": self.ir["model"],
            "parameterSet": self.ir["parameterSet"],
            "rows": len(self.trace),
            "time_s": [
                float(self.trace["time_s"].iloc[0]),
                float(self.trace["time_s"].iloc[-1]),
            ],
            "action_space": self.action_space,
            "observation_space": self.observation_space,
        }

    def _validate_trace(self) -> None:
        missing = [column for column in REQUIRED_COLUMNS if column not in self.trace.columns]
        if missing:
            raise ValueError(f"CSV is missing required columns: {missing}")
        if len(self.trace) < 2:
            raise ValueError("CSV must contain at least two data rows")

    def _observation(self) -> dict[str, float]:
        row = self.trace.iloc[self._index]
        return {column: float(row[column]) for column in OBSERVATION_COLUMNS}

    def _info(self, action: Any, reward_terms: dict[str, float]) -> dict[str, Any]:
        row = self.trace.iloc[self._index]
        return {
            "index": self._index,
            "time_s": float(row["time_s"]),
            "action": action,
            "action_ignored": True,
            "reward_terms": reward_terms,
        }

    def _reward(self, previous_index: int, current_index: int) -> tuple[float, dict[str, float]]:
        previous = self.trace.iloc[previous_index]
        current = self.trace.iloc[current_index]
        weights = self.reward_weights

        dt_hours = max(float(current["time_s"] - previous["time_s"]), 0.0) / 3600.0
        voltage = float(current["terminal_voltage"])
        voltage_violation = max(self.min_voltage - voltage, 0.0) + max(
            voltage - self.max_voltage,
            0.0,
        )
        delta_sei = max(float(current["sei_growth"] - previous["sei_growth"]), 0.0)
        delta_plating = max(
            float(current["lithium_plating"] - previous["lithium_plating"]),
            0.0,
        )
        heat = max(float(current["heat_generation"]), 0.0)
        overpotential = abs(float(current["negative_overpotential"])) + abs(
            float(current["positive_overpotential"])
        )

        terms = {
            "time": -weights.time_per_hour * dt_hours,
            "voltage_violation": -weights.voltage_violation * voltage_violation,
            "sei_growth": -weights.sei_growth * delta_sei,
            "lithium_plating": -weights.lithium_plating * delta_plating,
            "heat_generation": -weights.heat_generation * heat,
            "overpotential": -weights.overpotential * overpotential,
        }
        return sum(terms.values()), terms


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsl", default="sample.bry")
    parser.add_argument("--ir", default="build/sample.ir.json")
    parser.add_argument("--csv", default="results/sample.csv")
    parser.add_argument("--steps", type=int, default=5)
    parser.add_argument("--stride", type=int, default=1000)
    args = parser.parse_args()

    env = FixedBatteryDslEnv(args.dsl, args.ir, args.csv, stride=args.stride)
    observation, info = env.reset()
    print(json.dumps(env.summary(), ensure_ascii=False, indent=2))
    print(json.dumps({"reset": {"observation": observation, "info": info}}, ensure_ascii=False))

    for _ in range(args.steps):
        observation, reward, done, info = env.step("noop")
        print(
            json.dumps(
                {
                    "step": {
                        "reward": reward,
                        "done": done,
                        "observation": observation,
                        "info": info,
                    }
                },
                ensure_ascii=False,
            )
        )
        if done:
            break


if __name__ == "__main__":
    main()
