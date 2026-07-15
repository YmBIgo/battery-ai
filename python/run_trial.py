import argparse
import json
import shutil
import subprocess
import time
import traceback
from pathlib import Path
from typing import Any

from design_to_dsl import design_to_dsl, validate_design
from evaluate_trace import EvaluationConfig, evaluate_trace


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def run_trial(
    *,
    trial_dir: Path,
    design_path: Path | None,
    dsl_path: Path | None,
    timeout_s: float,
    expected_final_time_s: float | None,
    simulate: bool,
) -> dict[str, Any]:
    started_at = time.time()
    trial_dir.mkdir(parents=True, exist_ok=True)

    paths = {
        "trial_dir": trial_dir,
        "design": trial_dir / "design.json",
        "dsl": trial_dir / "input.bry",
        "ir": trial_dir / "ir.json",
        "csv": trial_dir / "result.csv",
        "metrics": trial_dir / "metrics.json",
        "status": trial_dir / "status.json",
        "compile_stdout": trial_dir / "compile.stdout.txt",
        "compile_stderr": trial_dir / "compile.stderr.txt",
    }

    status: dict[str, Any] = {
        "status": "running",
        "started_at_unix": started_at,
        "paths": {key: str(value) for key, value in paths.items()},
        "simulate": simulate,
        "timeout_s": timeout_s,
    }
    write_json(paths["status"], status)

    try:
        prepare_input(design_path, dsl_path, paths["design"], paths["dsl"])

        command = [
            "npm",
            "run",
            "compile",
            "--",
            str(paths["dsl"]),
            "--ir",
            str(paths["ir"]),
        ]
        if simulate:
            command.extend(["--output", str(paths["csv"])])
        else:
            command.extend(["--pybamm", str(trial_dir / "pybamm.py")])

        compile_result = run_command(
            command,
            timeout_s=timeout_s,
            stdout_path=paths["compile_stdout"],
            stderr_path=paths["compile_stderr"],
        )
        status["compile"] = compile_result

        if compile_result["returncode"] != 0:
            status["status"] = "failed"
            status["stage"] = "compile_or_simulate"
            status["error"] = f"command exited with {compile_result['returncode']}"
            return finish_status(paths["status"], status, started_at)

        if simulate:
            metrics = evaluate_trace(
                paths["csv"],
                EvaluationConfig(expected_final_time_s=expected_final_time_s),
            )
            write_json(paths["metrics"], metrics)
            status["metrics"] = {
                "score": metrics["score"],
                "completed": metrics["time"]["completed"],
                "final_time_s": metrics["time"]["final_s"],
            }

        status["status"] = "completed"
        status["stage"] = "done"
        return finish_status(paths["status"], status, started_at)
    except subprocess.TimeoutExpired as error:
        status["status"] = "timeout"
        status["stage"] = "compile_or_simulate"
        status["error"] = str(error)
        return finish_status(paths["status"], status, started_at)
    except Exception as error:
        status["status"] = "failed"
        status["stage"] = "exception"
        status["error"] = str(error)
        status["traceback"] = traceback.format_exc()
        return finish_status(paths["status"], status, started_at)


def prepare_input(
    source_design_path: Path | None,
    source_dsl_path: Path | None,
    target_design_path: Path,
    target_dsl_path: Path,
) -> None:
    if source_design_path and source_dsl_path:
        raise ValueError("Specify either --design or --dsl, not both")
    if not source_design_path and not source_dsl_path:
        raise ValueError("Specify --design or --dsl")

    if source_design_path:
        with source_design_path.open(encoding="utf8") as design_file:
            design = json.load(design_file)
        validate_design(design)
        write_json(target_design_path, design)
        target_dsl_path.write_text(design_to_dsl(design), encoding="utf8")
        return

    assert source_dsl_path is not None
    shutil.copyfile(source_dsl_path, target_dsl_path)


def run_command(
    command: list[str],
    *,
    timeout_s: float,
    stdout_path: Path,
    stderr_path: Path,
) -> dict[str, Any]:
    started_at = time.time()
    try:
        result = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            text=True,
            capture_output=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        stdout_path.write_text(error.stdout or "", encoding="utf8")
        stderr_path.write_text(error.stderr or "", encoding="utf8")
        raise

    stdout_path.write_text(result.stdout, encoding="utf8")
    stderr_path.write_text(result.stderr, encoding="utf8")
    return {
        "command": command,
        "returncode": result.returncode,
        "elapsed_s": time.time() - started_at,
    }


def finish_status(path: Path, status: dict[str, Any], started_at: float) -> dict[str, Any]:
    status["finished_at_unix"] = time.time()
    status["elapsed_s"] = status["finished_at_unix"] - started_at
    write_json(path, status)
    return status


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{json.dumps(value, ensure_ascii=False, indent=2)}\n", encoding="utf8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial-dir", default="build/trials/sample")
    parser.add_argument("--design")
    parser.add_argument("--dsl")
    parser.add_argument("--timeout-s", type=float, default=900)
    parser.add_argument("--expected-final-time-s", type=float)
    parser.add_argument(
        "--compile-only",
        action="store_true",
        help="Generate IR and PyBaMM script without running the PyBaMM simulation.",
    )
    args = parser.parse_args()

    status = run_trial(
        trial_dir=Path(args.trial_dir),
        design_path=Path(args.design) if args.design else None,
        dsl_path=Path(args.dsl) if args.dsl else None,
        timeout_s=args.timeout_s,
        expected_final_time_s=args.expected_final_time_s,
        simulate=not args.compile_only,
    )
    print(json.dumps(status, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
