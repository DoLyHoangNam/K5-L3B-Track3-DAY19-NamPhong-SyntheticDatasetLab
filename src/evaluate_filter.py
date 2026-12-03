"""Re-verify raw runs with v1 & v2, dedupe, export datasets, and print reproducible stats.

Owner: Phong (Thanh vien 2 — Phan 2: Cham, loc & thong ke).
Run: python -m src.evaluate_filter --input data/raw_runs.jsonl
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from src.env import ShiftGridEnv
from src.schema import ShiftGridTask
from src.verifier import verify_v1, verify_v2


def canonical_schedule_key(schedule: dict[str, list[str]]) -> str:
    """Canonical representation of a schedule for exact deduplication per seed."""
    normalized = {slot: sorted(emps) for slot, emps in sorted(schedule.items())}
    return json.dumps(normalized, sort_keys=True, ensure_ascii=False)


def evaluate_and_filter(
    input_path: Path,
    kept_path: Path,
    rejected_path: Path,
    dpo_path: Path,
    summary_path: Path,
) -> dict[str, Any]:
    if not input_path.exists():
        raise SystemExit(f"ERROR: Input file not found: {input_path}")

    records: list[dict[str, Any]] = []
    with input_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))

    if not records:
        raise SystemExit(f"ERROR: No records found in {input_path}")

    kept: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen_canonical: set[tuple[int, str]] = set()

    v1_pass_count = 0
    v2_pass_count = 0
    v1_pass_v2_fail = 0
    duplicate_pass_dropped = 0
    fail_reason_counts: Counter[str] = Counter()

    per_seed_pass: dict[int, list[dict[str, Any]]] = defaultdict(list)
    per_seed_fail: dict[int, list[dict[str, Any]]] = defaultdict(list)
    per_seed_total: Counter[int] = Counter()
    models_seen: Counter[str] = Counter()
    difficulties_seen: Counter[str] = Counter()
    temps_seen: Counter[float] = Counter()

    env = ShiftGridEnv()

    for rec in records:
        seed = int(rec["seed"])
        task = ShiftGridTask.from_dict(rec["task"])
        raw_text = str(rec.get("raw_response", ""))

        models_seen[str(rec.get("model", "unknown"))] += 1
        difficulties_seen[task.difficulty] += 1
        temps_seen[float(rec.get("temperature", -1))] += 1
        per_seed_total[seed] += 1

        r1 = verify_v1(task, raw_text)
        r2 = verify_v2(task, raw_text)

        if r1.passed:
            v1_pass_count += 1
        if r2.passed:
            v2_pass_count += 1
        if r1.passed and not r2.passed:
            v1_pass_v2_fail += 1

        # Replay parsed schedule through stateful environment to record trajectory
        trajectory: list[dict[str, Any]] = []
        if r2.parsed_schedule is not None:
            env.load_task(task)
            trajectory = env.replay_schedule(r2.parsed_schedule)

        enriched = {
            "seed": seed,
            "attempt": int(rec["attempt"]),
            "difficulty": task.difficulty,
            "model": rec.get("model"),
            "temperature": rec.get("temperature"),
            "prompt": rec.get("prompt"),
            "raw_response": raw_text,
            "parsed_schedule": r2.parsed_schedule,
            "trajectory_steps": len(trajectory),
            "trajectory": trajectory,
            "verify_v1_passed": r1.passed,
            "verify_v2": r2.to_dict(),
        }

        if r2.passed and r2.parsed_schedule is not None:
            per_seed_pass[seed].append(enriched)
            canon = canonical_schedule_key(r2.parsed_schedule)
            key = (seed, canon)
            if key in seen_canonical:
                duplicate_pass_dropped += 1
            else:
                seen_canonical.add(key)
                kept.append(enriched)
        else:
            fail_reason_counts[r2.reason_code] += 1
            per_seed_fail[seed].append(enriched)
            rejected.append(enriched)

    # Build DPO pairs (chosen PASS vs rejected FAIL) for tasks that have both
    dpo_pairs: list[dict[str, Any]] = []
    all_seeds = sorted(per_seed_total.keys())
    tasks_with_pass = 0
    tasks_all_pass = 0
    tasks_all_fail = 0
    tasks_mixed = 0

    for seed in all_seeds:
        n_tot = per_seed_total[seed]
        n_p = len(per_seed_pass[seed])
        n_f = len(per_seed_fail[seed])
        if n_p >= 1:
            tasks_with_pass += 1
        if n_p == n_tot:
            tasks_all_pass += 1
        elif n_p == 0:
            tasks_all_fail += 1
        else:
            tasks_mixed += 1
            # Pair first unique chosen with first rejected for clean 1-pair-per-mixed-task DPO set
            chosen = per_seed_pass[seed][0]
            rej = per_seed_fail[seed][0]
            dpo_pairs.append(
                {
                    "seed": seed,
                    "difficulty": chosen["difficulty"],
                    "prompt": chosen["prompt"],
                    "chosen": chosen["raw_response"],
                    "rejected": rej["raw_response"],
                    "rejected_reason_code": rej["verify_v2"]["reason_code"],
                    "rejected_reasons": rej["verify_v2"]["reasons"],
                }
            )

    # Write output files
    for path in (kept_path, rejected_path, dpo_path, summary_path):
        path.parent.mkdir(parents=True, exist_ok=True)

    with kept_path.open("w", encoding="utf-8") as f:
        for row in kept:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    with rejected_path.open("w", encoding="utf-8") as f:
        for row in rejected:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    with dpo_path.open("w", encoding="utf-8") as f:
        for row in dpo_pairs:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    total_runs = len(records)
    summary: dict[str, Any] = {
        "input_file": str(input_path),
        "models": dict(models_seen),
        "difficulties": dict(difficulties_seen),
        "temperatures": {str(k): v for k, v in temps_seen.items()},
        "num_tasks": len(all_seeds),
        "seed_range": [min(all_seeds), max(all_seeds)],
        "total_runs": total_runs,
        "v1_pass_count": v1_pass_count,
        "v1_pass_rate": round(v1_pass_count / total_runs, 4),
        "v2_pass_count": v2_pass_count,
        "v2_pass_rate": round(v2_pass_count / total_runs, 4),
        "v1_false_positives_caught_by_v2": v1_pass_v2_fail,
        "kept_after_dedupe": len(kept),
        "duplicate_pass_dropped": duplicate_pass_dropped,
        "rejected_count": len(rejected),
        "tasks_with_at_least_1_pass": tasks_with_pass,
        "tasks_mixed_pass_and_fail": tasks_mixed,
        "tasks_all_pass": tasks_all_pass,
        "tasks_all_fail": tasks_all_fail,
        "dpo_pairs_exported": len(dpo_pairs),
        "fail_reason_breakdown": dict(fail_reason_counts.most_common()),
    }

    summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate, filter, and summarize ShiftGrid runs.")
    parser.add_argument("--input", default="data/raw_runs.jsonl")
    parser.add_argument("--kept", default="data/dataset_kept.jsonl")
    parser.add_argument("--rejected", default="data/dataset_rejected.jsonl")
    parser.add_argument("--dpo", default="data/dpo_pairs.jsonl")
    parser.add_argument("--summary", default="data/summary.json")
    args = parser.parse_args()

    s = evaluate_and_filter(
        input_path=Path(args.input),
        kept_path=Path(args.kept),
        rejected_path=Path(args.rejected),
        dpo_path=Path(args.dpo),
        summary_path=Path(args.summary),
    )

    print("=== ShiftGrid Evaluation & Filtering Summary ===")
    print(f"Models           : {s['models']}")
    print(f"Difficulties     : {s['difficulties']} | Temps: {s['temperatures']}")
    print(f"Tasks (N)        : {s['num_tasks']} (seeds {s['seed_range'][0]}..{s['seed_range'][1]})")
    print(f"Total runs       : {s['total_runs']}")
    print(f"Verifier v1 PASS : {s['v1_pass_count']}/{s['total_runs']} ({s['v1_pass_rate']*100:.1f}%)")
    print(f"Verifier v2 PASS : {s['v2_pass_count']}/{s['total_runs']} ({s['v2_pass_rate']*100:.1f}%)")
    print(f"Caught v1 -> v2  : {s['v1_false_positives_caught_by_v2']} runs")
    print(f"Kept (deduped)   : {s['kept_after_dedupe']} (dropped {s['duplicate_pass_dropped']} duplicate PASS)")
    print(f"Rejected (FAIL)  : {s['rejected_count']}")
    print(
        f"Task split       : >=1 PASS={s['tasks_with_at_least_1_pass']} | "
        f"MIXED (PASS+FAIL)={s['tasks_mixed_pass_and_fail']} | "
        f"ALL_PASS={s['tasks_all_pass']} | ALL_FAIL={s['tasks_all_fail']}"
    )
    print(f"DPO pairs        : {s['dpo_pairs_exported']}")
    print("FAIL breakdown   :")
    for code, cnt in s["fail_reason_breakdown"].items():
        print(f"  - {code:<26}: {cnt}")


if __name__ == "__main__":
    main()
