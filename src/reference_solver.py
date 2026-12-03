"""Exact backtracking reference solver for ShiftGrid tasks.

Proves every generated seed is solvable before running any LLM.
Owner: Thanh vien 1.
"""

from __future__ import annotations

import argparse
from itertools import combinations

from src.schema import ShiftGridTask


def _slot_day(slot: str) -> int:
    # Format: "D{day}_{shift}"
    return int(slot.split("_")[0][1:])


def solve_task(
    task: ShiftGridTask, max_nodes: int = 50000
) -> dict[str, list[str]] | None:
    """Find a valid schedule of size `min_staff` per shift using backtracking + pruning."""
    emp_map = {e.id: e for e in task.employees}
    conflict_set = {frozenset(pair) for pair in task.conflicts}
    slots = task.slots
    n_slots = len(slots)
    k = task.min_staff

    # Precompute valid employee combinations per slot (respecting availability, lead, conflicts)
    slot_candidates: list[list[tuple[str, ...]]] = []
    for slot in slots:
        day = _slot_day(slot)
        avail = [e.id for e in task.employees if day not in e.unavailable_days]
        combos: list[tuple[str, ...]] = []
        for comb in combinations(avail, k):
            if not any(emp_map[eid].role == "lead" for eid in comb):
                continue
            has_conflict = False
            for a, b in combinations(comb, 2):
                if frozenset((a, b)) in conflict_set:
                    has_conflict = True
                    break
            if not has_conflict:
                combos.append(comb)
        if not combos:
            return None
        slot_candidates.append(combos)

    counts = {e.id: 0 for e in task.employees}
    assignment: list[tuple[str, ...]] = []
    nodes = 0

    def backtrack(idx: int, prev_set: frozenset[str]) -> bool:
        nonlocal nodes
        if idx == n_slots:
            return True
        nodes += 1
        if nodes > max_nodes:
            return False

        remaining_slots = n_slots - idx
        # Quick lower-bound capacity check
        remaining_cap = sum(
            min(emp_map[eid].max_shifts - counts[eid], (remaining_slots + 1) // 2)
            for eid in counts
        )
        if remaining_cap < remaining_slots * k:
            return False

        # Prefer combinations with lower current utilization to balance load early
        ordered = sorted(
            slot_candidates[idx],
            key=lambda comb: sum(counts[eid] for eid in comb),
        )

        for comb in ordered:
            if any(eid in prev_set for eid in comb):
                continue
            if any(counts[eid] + 1 > emp_map[eid].max_shifts for eid in comb):
                continue

            for eid in comb:
                counts[eid] += 1
            assignment.append(comb)

            if backtrack(idx + 1, frozenset(comb)):
                return True

            assignment.pop()
            for eid in comb:
                counts[eid] -= 1

        return False

    if backtrack(0, frozenset()):
        return {slots[i]: list(assignment[i]) for i in range(n_slots)}
    return None


def main() -> None:
    from src.env import ShiftGridEnv
    from src.verifier import verify_v2
    from src.schema import END_MARKER, START_MARKER
    import json

    parser = argparse.ArgumentParser(description="Verify all seeds are solvable.")
    parser.add_argument("--difficulty", default="medium", choices=["easy", "medium", "hard"])
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--num-seeds", type=int, default=50)
    args = parser.parse_args()

    env = ShiftGridEnv(difficulty=args.difficulty)
    solved = 0
    verified = 0
    for seed in range(args.start_seed, args.start_seed + args.num_seeds):
        env.reset(seed, ensure_solvable=True)
        assert env.task is not None
        sol = solve_task(env.task)
        if sol is not None:
            solved += 1
            raw = f"{START_MARKER}\n{json.dumps(sol)}\n{END_MARKER}"
            res = verify_v2(env.task, raw)
            if res.passed:
                verified += 1
            else:
                print(f"[BUG] seed={seed} reference solution failed v2: {res.reasons}")
        else:
            print(f"[UNSOLVABLE] seed={seed}")

    print(
        f"Difficulty={args.difficulty} | seeds {args.start_seed}..{args.start_seed + args.num_seeds - 1} | "
        f"solved={solved}/{args.num_seeds} | verified_v2={verified}/{args.num_seeds}"
    )


if __name__ == "__main__":
    main()
