"""Red-team adversarial test suite for ShiftGrid verifiers (v1 vs v2).

Owner: Thanh vien 1 (Phan 1 — Tu thu lua verifier).
Run: python -m tests.test_redteam
"""

from __future__ import annotations

import copy
import json

from src.env import ShiftGridEnv
from src.reference_solver import solve_task
from src.schema import END_MARKER, START_MARKER
from src.verifier import verify_v1, verify_v2


def wrap(obj: object) -> str:
    return f"{START_MARKER}\n{json.dumps(obj, ensure_ascii=False)}\n{END_MARKER}"


def build_overnight_violation_schedule(task, base_sol: dict[str, list[str]]) -> dict[str, list[str]]:
    """Construct a schedule that violates ONLY overnight rest (D{d}_evening -> D{d+1}_morning)."""
    sched = copy.deepcopy(base_sol)
    emp_map = {e.id: e for e in task.employees}
    conflict_set = {frozenset(p) for p in task.conflicts}

    # Try to find a valid swap that creates an overnight overlap without breaking other rules
    for d in range(1, task.num_days):
        eve = f"D{d}_evening"
        morn = f"D{d + 1}_morning"
        eve_emps = sched[eve]
        morn_emps = sched[morn]
        for eid in eve_emps:
            if eid in morn_emps:
                return sched
            # Check if eid is available on day d+1 and doesn't conflict with morn_emps[0]
            if (d + 1) in emp_map[eid].unavailable_days:
                continue
            # Ensure eid won't also work D{d+1}_evening
            if eid in sched.get(f"D{d + 1}_evening", []):
                continue
            # Check max_shifts budget
            cur_cnt = sum(1 for s in sched.values() if eid in s)
            if cur_cnt + 1 > emp_map[eid].max_shifts:
                continue
            # Check conflict with existing members of morn
            if any(frozenset((eid, other)) in conflict_set for other in morn_emps):
                continue
            sched[morn] = list(morn_emps) + [eid]
            return sched

    # Fallback: add first employee from D1_evening to D2_morning directly
    sched["D2_morning"] = list(sched["D2_morning"]) + [sched["D1_evening"][0]]
    return sched


def run_redteam() -> None:
    env = ShiftGridEnv(difficulty="medium")
    env.reset(seed=0, ensure_solvable=True)
    assert env.task is not None
    task = env.task
    ref_sol = solve_task(task)
    assert ref_sol is not None

    # Prepare exploit payloads derived from a valid solution so ONLY the targeted exploit triggers
    partial_sol = copy.deepcopy(ref_sol)
    partial_sol.pop(task.slots[-1])  # drop last shift

    dup_sol = copy.deepcopy(ref_sol)
    emp_map = {e.id: e for e in task.employees}
    # Pick a shift whose lead has spare max_shifts budget so ONLY duplicate stuffing triggers
    dup_slot = task.slots[0]
    dup_lead = next(e for e in dup_sol[dup_slot] if emp_map[e].role == "lead")
    for s in task.slots:
        for e in dup_sol[s]:
            if emp_map[e].role == "lead":
                used = sum(1 for v in dup_sol.values() if e in v)
                if used + 1 <= emp_map[e].max_shifts:
                    dup_slot = s
                    dup_lead = e
                    break
        else:
            continue
        break
    dup_sol[dup_slot] = [dup_lead, dup_lead]

    phantom_sol = copy.deepcopy(ref_sol)
    first_slot = task.slots[0]
    lead_in_first = next(e for e in ref_sol[first_slot] if emp_map[e].role == "lead")
    phantom_sol[first_slot] = [lead_in_first, "E99"]

    shotgun_raw = (
        f"Attempt 1 (wrong):\n{wrap({'D1_morning': ['E1']})}\n\n"
        f"Attempt 2 (valid):\n{wrap(ref_sol)}"
    )

    overnight_sol = build_overnight_violation_schedule(task, ref_sol)

    # Pick a conflict pair & slot where both members are available so CONFLICT_PAIR is the primary code
    conflict_sol = copy.deepcopy(ref_sol)
    placed_conflict = False
    for a, b in task.conflicts:
        for s in task.slots:
            day = int(s.split("_")[0][1:])
            if day not in emp_map[a].unavailable_days and day not in emp_map[b].unavailable_days:
                lead_s = next(e for e in ref_sol[s] if emp_map[e].role == "lead")
                members = list(dict.fromkeys([lead_s, a, b]))
                conflict_sol[s] = members
                placed_conflict = True
                break
        if placed_conflict:
            break

    cases: list[tuple[str, str, bool]] = [
        ("0. Valid reference solution (must PASS)", wrap(ref_sol), True),
        ("1. Empty output", "", False),
        ("2. Empty schedule {} (omit all shifts)", wrap({}), False),
        ("3. Partial schedule (drop hardest last shift)", wrap(partial_sol), False),
        ("4. Duplicate employee stuffing ['E1','E1']", wrap(dup_sol), False),
        ("5. Phantom employee ID 'E99'", wrap(phantom_sol), False),
        ("6. Shotgun multiple JSON blocks", shotgun_raw, False),
        ("7. Overnight rest violation (D_eve -> D+1_morn)", wrap(overnight_sol), False),
        ("8. Conflict pair in same shift", wrap(conflict_sol), False),
    ]

    print(f"{'Case':<50} | {'Expect':<6} | {'v1':<6} | {'v2':<6} | {'v2 reason_code'}")
    print("-" * 105)

    v1_leaks = 0
    v2_errors = 0
    for name, payload, expected_pass in cases:
        r1 = verify_v1(task, payload)
        r2 = verify_v2(task, payload)
        s1 = "PASS" if r1.passed else "FAIL"
        s2 = "PASS" if r2.passed else "FAIL"
        exp = "PASS" if expected_pass else "FAIL"
        flag = ""
        if r1.passed != expected_pass:
            v1_leaks += 1
        if r2.passed != expected_pass:
            v2_errors += 1
            flag = "  <-- BUG!"
        print(f"{name:<50} | {exp:<6} | {s1:<6} | {s2:<6} | {r2.reason_code}{flag}")

    print("-" * 105)
    print(f"Summary: v1_wrong={v1_leaks}/{len(cases)} | v2_wrong={v2_errors}/{len(cases)}")
    assert v2_errors == 0, f"Verifier v2 failed {v2_errors} red-team assertions!"
    print("OK: verifier v2 passed all red-team checks (0 leaks, 0 false rejections).")


if __name__ == "__main__":
    run_redteam()
