import argparse
import json
import random
import time
from pathlib import Path
from typing import Any

from generate_design import read_space, sample_design
from run_trial import run_trial, write_json


def random_search(
    *,
    out_dir: Path,
    trials: int,
    seed: int | None,
    timeout_s: float,
    expected_final_time_s: float | None,
    simulate: bool,
    space_path: str | None,
) -> dict[str, Any]:
    started_at = time.time()
    if trials < 1:
        raise ValueError("--trials must be 1 or greater")

    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    space = read_space(space_path)

    results = []
    for index in range(trials):
        trial_name = f"trial_{index:04d}"
        trial_dir = out_dir / trial_name
        design = sample_design(rng, name=f"探索セル{index:04d}", space=space)
        design_path = trial_dir / "candidate.design.json"
        write_json(design_path, design)

        print(f"[{index + 1}/{trials}] running {trial_name}")
        status = run_trial(
            trial_dir=trial_dir,
            design_path=design_path,
            dsl_path=None,
            timeout_s=timeout_s,
            expected_final_time_s=expected_final_time_s,
            simulate=simulate,
        )

        result = summarize_trial(trial_name, status)
        results.append(result)
        write_summary(out_dir, results, started_at, seed, simulate)

        score = result.get("score")
        print(
            f"[{index + 1}/{trials}] {trial_name} {result['status']}"
            + (f" score={score}" if score is not None else "")
        )

    return write_summary(out_dir, results, started_at, seed, simulate)


def summarize_trial(trial_name: str, status: dict[str, Any]) -> dict[str, Any]:
    result = {
        "trial": trial_name,
        "status": status["status"],
        "stage": status.get("stage"),
        "elapsed_s": status.get("elapsed_s"),
        "trial_dir": status["paths"]["trial_dir"],
        "design": status["paths"]["design"],
        "dsl": status["paths"]["dsl"],
        "ir": status["paths"]["ir"],
        "csv": status["paths"]["csv"],
        "metrics": status["paths"]["metrics"],
        "status_json": status["paths"]["status"],
        "error": status.get("error"),
    }

    if "metrics" in status:
        result.update(
            {
                "score": status["metrics"]["score"],
                "completed": status["metrics"]["completed"],
                "final_time_s": status["metrics"]["final_time_s"],
            }
        )

    return result


def write_summary(
    out_dir: Path,
    results: list[dict[str, Any]],
    started_at: float,
    seed: int | None,
    simulate: bool,
) -> dict[str, Any]:
    completed = [item for item in results if item["status"] == "completed"]
    scored = [item for item in completed if "score" in item]
    best = max(scored, key=lambda item: item["score"]) if scored else None
    summary = {
        "started_at_unix": started_at,
        "updated_at_unix": time.time(),
        "elapsed_s": time.time() - started_at,
        "seed": seed,
        "simulate": simulate,
        "trial_count": len(results),
        "completed_count": len(completed),
        "failed_count": len([item for item in results if item["status"] == "failed"]),
        "timeout_count": len([item for item in results if item["status"] == "timeout"]),
        "best": best,
        "results": sorted(
            results,
            key=lambda item: item.get("score", float("-inf")),
            reverse=True,
        ),
    }
    write_json(out_dir / "summary.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="build/search/random")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--timeout-s", type=float, default=900)
    parser.add_argument("--expected-final-time-s", type=float)
    parser.add_argument("--space", help="optional JSON search-space override")
    parser.add_argument(
        "--compile-only",
        action="store_true",
        help="Generate IR and PyBaMM script for each trial without running simulations.",
    )
    args = parser.parse_args()

    summary = random_search(
        out_dir=Path(args.out_dir),
        trials=args.trials,
        seed=args.seed,
        timeout_s=args.timeout_s,
        expected_final_time_s=args.expected_final_time_s,
        simulate=not args.compile_only,
        space_path=args.space,
    )
    print(json.dumps(summary["best"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
