"""ShiftGrid stateful environment: reset(seed), actions, step(action), prompt rendering.

Owner: Thanh vien 1 (Phan 1 — Environment & Verifier).
"""

from __future__ import annotations

import json
import random
from typing import Any

from src.schema import (
    END_MARKER,
    SHIFTS_PER_DAY,
    START_MARKER,
    Employee,
    ShiftGridTask,
)

DIFFICULTY_CONFIGS: dict[str, dict[str, Any]] = {
    "easy": {
        "num_days": 3,
        "num_employees": 6,
        "num_leads": 3,
        "min_staff": 2,
        "max_shifts_range": (3, 4),
        "unavailable_days_range": (0, 1),
        "num_conflicts": 1,
    },
    "medium": {
        "num_days": 5,
        "num_employees": 8,
        "num_leads": 4,
        "min_staff": 2,
        "max_shifts_range": (3, 4),
        "unavailable_days_range": (1, 2),
        "num_conflicts": 3,
    },
    "hard": {
        "num_days": 6,
        "num_employees": 9,
        "num_leads": 4,
        "min_staff": 2,
        "max_shifts_range": (4, 5),
        "unavailable_days_range": (1, 2),
        "num_conflicts": 5,
    },
}


def build_slots(num_days: int) -> list[str]:
    return [
        f"D{day}_{shift}"
        for day in range(1, num_days + 1)
        for shift in SHIFTS_PER_DAY
    ]


def _sample_candidate_task(
    seed: int, difficulty: str, attempt: int
) -> ShiftGridTask:
    if difficulty not in DIFFICULTY_CONFIGS:
        raise ValueError(
            f"Unknown difficulty '{difficulty}'. Choose from {list(DIFFICULTY_CONFIGS)}."
        )
    cfg = DIFFICULTY_CONFIGS[difficulty]
    diff_offset = {"easy": 11, "medium": 23, "hard": 37}[difficulty]
    rng = random.Random(seed * 10007 + attempt * 97 + diff_offset)

    num_days = cfg["num_days"]
    num_employees = cfg["num_employees"]
    num_leads = cfg["num_leads"]
    min_staff = cfg["min_staff"]
    slots = build_slots(num_days)
    all_days = list(range(1, num_days + 1))

    employees: list[Employee] = []
    lo_ms, hi_ms = cfg["max_shifts_range"]
    lo_un, hi_un = cfg["unavailable_days_range"]

    for idx in range(1, num_employees + 1):
        role = "lead" if idx <= num_leads else "staff"
        # Leads get slightly higher shift budget on average so tasks stay tight yet solvable
        max_shifts = rng.randint(lo_ms, hi_ms)
        if role == "lead" and max_shifts < hi_ms and rng.random() < 0.5:
            max_shifts = hi_ms
        n_unavail = rng.randint(lo_un, hi_un)
        unavail = sorted(rng.sample(all_days, k=n_unavail))
        employees.append(
            Employee(
                id=f"E{idx}",
                role=role,
                max_shifts=max_shifts,
                unavailable_days=unavail,
            )
        )

    all_pairs = [
        (f"E{i}", f"E{j}")
        for i in range(1, num_employees + 1)
        for j in range(i + 1, num_employees + 1)
    ]
    conflicts = sorted(rng.sample(all_pairs, k=min(cfg["num_conflicts"], len(all_pairs))))

    return ShiftGridTask(
        seed=seed,
        difficulty=difficulty,
        num_days=num_days,
        min_staff=min_staff,
        slots=slots,
        employees=employees,
        conflicts=conflicts,
    )


def format_task_prompt(task: ShiftGridTask) -> str:
    """Render a clear, unambiguous prompt for the LLM."""
    emp_lines = []
    for e in task.employees:
        unavail_str = (
            ", ".join(f"D{d}" for d in e.unavailable_days)
            if e.unavailable_days
            else "none"
        )
        emp_lines.append(
            f"- {e.id}: role={e.role}, max_shifts={e.max_shifts}, unavailable_days=[{unavail_str}]"
        )

    conflict_lines = (
        "\n".join(f"- ({a}, {b}) cannot work the same shift" for a, b in task.conflicts)
        if task.conflicts
        else "- none"
    )

    example_json = json.dumps(
        {task.slots[0]: ["E1", "E4"], task.slots[1]: ["E2", "E5"]},
        ensure_ascii=False,
    )

    return f"""You are a shift scheduler. Create a valid work schedule covering ALL {len(task.slots)} shifts below.

SHIFTS (in chronological order):
{", ".join(task.slots)}

EMPLOYEES:
{chr(10).join(emp_lines)}

CONFLICT PAIRS:
{conflict_lines}

HARD CONSTRAINTS (every single one must be satisfied):
1. Include ALL {len(task.slots)} shifts listed above and NO extra keys.
2. Each shift must have at least {task.min_staff} DISTINCT valid employees from the list above.
3. Each shift must have at least 1 employee with role=lead.
4. No employee may work on any day in their unavailable_days.
5. No consecutive shifts: an employee cannot work two adjacent shifts in chronological order (i.e., cannot work both morning and evening of the same day, AND cannot work evening of day d followed by morning of day d+1).
6. Each employee's total assigned shifts across the whole schedule must not exceed their max_shifts.
7. No conflict pair may be assigned to the same shift.

OUTPUT FORMAT:
You may think step by step first, then output EXACTLY ONE final JSON object wrapped between {START_MARKER} and {END_MARKER}.
Example snippet (partial, your output must include ALL {len(task.slots)} shifts):
{START_MARKER}
{example_json}
{END_MARKER}
"""


class ShiftGridEnv:
    """Stateful ShiftGrid environment with reset / actions / step / verify."""

    ACTIONS = ("assign", "unassign", "submit")

    def __init__(self, difficulty: str = "medium", max_steps: int = 200) -> None:
        self.difficulty = difficulty
        self.max_steps = max_steps
        self.task: ShiftGridTask | None = None
        self.state: dict[str, list[str]] = {}
        self.trajectory: list[dict[str, Any]] = []
        self.done: bool = False

    def reset(self, seed: int, ensure_solvable: bool = True) -> dict[str, Any]:
        """Deterministically create a ShiftGrid task from seed and reset state."""
        from src.reference_solver import solve_task

        chosen: ShiftGridTask | None = None
        for attempt in range(50):
            cand = _sample_candidate_task(seed=seed, difficulty=self.difficulty, attempt=attempt)
            if not ensure_solvable or solve_task(cand, max_nodes=15000) is not None:
                chosen = cand
                break
        if chosen is None:
            raise RuntimeError(
                f"Could not find a solvable task for seed={seed}, difficulty={self.difficulty}"
            )

        self.task = chosen
        self.state = {slot: [] for slot in chosen.slots}
        self.trajectory = []
        self.done = False
        return {
            "task": chosen.to_dict(),
            "prompt": format_task_prompt(chosen),
            "state": self.get_state_copy(),
        }

    def load_task(self, task: ShiftGridTask) -> None:
        """Reset environment directly from an existing ShiftGridTask object."""
        self.task = task
        self.difficulty = task.difficulty
        self.state = {slot: [] for slot in task.slots}
        self.trajectory = []
        self.done = False

    def get_state_copy(self) -> dict[str, list[str]]:
        return {slot: list(emps) for slot, emps in self.state.items()}

    def step(self, action: dict[str, Any]) -> tuple[dict[str, Any], bool, dict[str, Any]]:
        """Apply one action ('assign' | 'unassign' | 'submit') and record trajectory."""
        if self.task is None:
            raise RuntimeError("Call reset(seed) or load_task(task) before step().")
        if self.done:
            return self.get_state_copy(), True, {"error": "ENV_ALREADY_DONE"}

        act_type = action.get("type")
        info: dict[str, Any] = {"ok": True}

        if act_type == "assign":
            slot = str(action.get("slot", ""))
            emp = str(action.get("employee", ""))
            self.state.setdefault(slot, []).append(emp)
        elif act_type == "unassign":
            slot = str(action.get("slot", ""))
            emp = str(action.get("employee", ""))
            if slot in self.state and emp in self.state[slot]:
                self.state[slot].remove(emp)
            else:
                info = {"ok": False, "error": "NOTHING_TO_UNASSIGN"}
        elif act_type == "submit":
            self.done = True
        else:
            info = {"ok": False, "error": f"UNKNOWN_ACTION:{act_type}"}

        self.trajectory.append(
            {
                "step": len(self.trajectory) + 1,
                "action": dict(action),
                "info": info,
            }
        )

        if len(self.trajectory) >= self.max_steps and not self.done:
            self.done = True
            info["truncated"] = True

        return self.get_state_copy(), self.done, info

    def replay_schedule(self, schedule: dict[str, list[str]]) -> list[dict[str, Any]]:
        """Replay a full schedule dict as a sequence of assign actions + submit."""
        if self.task is None:
            raise RuntimeError("Environment must be reset before replaying a schedule.")
        self.state = {slot: [] for slot in self.task.slots}
        self.trajectory = []
        self.done = False

        for slot, emps in schedule.items():
            if isinstance(emps, list):
                for emp in emps:
                    self.step({"type": "assign", "slot": slot, "employee": emp})
        self.step({"type": "submit"})
        return list(self.trajectory)
