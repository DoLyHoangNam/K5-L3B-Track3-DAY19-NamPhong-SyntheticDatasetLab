"""Unit tests for ShiftGridEnv, reference_solver, and verify_v2 edge cases.

Owner: Do Ly Hoang Nam (TV1 — Phan 1).
Run: python -m unittest tests/test_env_and_verifier.py -v
"""

from __future__ import annotations

import copy
import json
import unittest

from src.env import ShiftGridEnv
from src.reference_solver import solve_task
from src.schema import END_MARKER, START_MARKER
from src.verifier import verify_v2


def wrap_json(obj: object) -> str:
    return f"{START_MARKER}\n{json.dumps(obj, ensure_ascii=False)}\n{END_MARKER}"


class TestShiftGridEnvAndVerifier(unittest.TestCase):
    def setUp(self) -> None:
        self.env = ShiftGridEnv(difficulty="medium")
        self.obs = self.env.reset(seed=0, ensure_solvable=True)
        assert self.env.task is not None
        self.task = self.env.task
        self.ref_sol = solve_task(self.task)
        assert self.ref_sol is not None

    def test_reset_is_deterministic(self) -> None:
        env2 = ShiftGridEnv(difficulty="medium")
        obs2 = env2.reset(seed=0, ensure_solvable=True)
        self.assertEqual(self.obs["task"], obs2["task"])
        self.assertEqual(self.obs["prompt"], obs2["prompt"])

    def test_step_assign_unassign_submit(self) -> None:
        slot = self.task.slots[0]
        s1, done, info = self.env.step({"type": "assign", "slot": slot, "employee": "E1"})
        self.assertFalse(done)
        self.assertTrue(info["ok"])
        self.assertEqual(s1[slot], ["E1"])

        s2, done, info = self.env.step({"type": "unassign", "slot": slot, "employee": "E1"})
        self.assertFalse(done)
        self.assertTrue(info["ok"])
        self.assertEqual(s2[slot], [])

        _, done, _ = self.env.step({"type": "submit"})
        self.assertTrue(done)
        self.assertEqual(len(self.env.trajectory), 3)

    def test_replay_schedule_matches_state(self) -> None:
        traj = self.env.replay_schedule(self.ref_sol)
        self.assertTrue(self.env.done)
        expected_steps = sum(len(v) for v in self.ref_sol.values()) + 1
        self.assertEqual(len(traj), expected_steps)
        self.assertEqual(self.env.get_state_copy(), self.ref_sol)

    def test_verify_v2_passes_reference_solution(self) -> None:
        res = verify_v2(self.task, wrap_json(self.ref_sol))
        self.assertTrue(res.passed, msg=f"Unexpected failure: {res.reasons}")
        self.assertEqual(res.reason_code, "PASS")

    def test_verify_v2_parse_errors(self) -> None:
        self.assertEqual(verify_v2(self.task, "").reason_code, "EMPTY_OUTPUT")
        self.assertEqual(verify_v2(self.task, '{"D1_morning": ["E1"]}').reason_code, "MISSING_FORMAT_MARKERS")
        self.assertEqual(
            verify_v2(self.task, f"{START_MARKER}{{not json}}{END_MARKER}").reason_code,
            "INVALID_JSON",
        )
        self.assertEqual(verify_v2(self.task, wrap_json(["E1", "E2"])).reason_code, "INVALID_SCHEMA")
        self.assertEqual(
            verify_v2(self.task, wrap_json({"D1_morning": "E1"})).reason_code,
            "INVALID_SCHEMA",
        )

    def test_verify_v2_extra_slot(self) -> None:
        bad = copy.deepcopy(self.ref_sol)
        bad["D99_morning"] = ["E1", "E2"]
        res = verify_v2(self.task, wrap_json(bad))
        self.assertFalse(res.passed)
        self.assertEqual(res.reason_code, "EXTRA_SLOTS")

    def test_verify_v2_understaffed(self) -> None:
        bad = copy.deepcopy(self.ref_sol)
        bad[self.task.slots[0]] = [bad[self.task.slots[0]][0]]
        res = verify_v2(self.task, wrap_json(bad))
        self.assertFalse(res.passed)
        self.assertEqual(res.reason_code, "UNDERSTAFFED")

    def test_verify_v2_missing_lead(self) -> None:
        bad = copy.deepcopy(self.ref_sol)
        staff_ids = [e.id for e in self.task.employees if e.role == "staff"]
        bad[self.task.slots[0]] = staff_ids[: self.task.min_staff]
        res = verify_v2(self.task, wrap_json(bad))
        self.assertFalse(res.passed)
        self.assertIn("MISSING_LEAD", [res.reason_code] + [r for r in res.reasons if "lead" in r])

    def test_verify_v2_unavailable_day(self) -> None:
        bad = copy.deepcopy(self.ref_sol)
        emp_with_unavail = next(e for e in self.task.employees if e.unavailable_days)
        unavail_day = emp_with_unavail.unavailable_days[0]
        slot = f"D{unavail_day}_morning"
        if emp_with_unavail.id not in bad[slot]:
            bad[slot] = list(bad[slot]) + [emp_with_unavail.id]
        res = verify_v2(self.task, wrap_json(bad))
        self.assertFalse(res.passed)
        self.assertTrue(any("unavailable" in r for r in res.reasons))

    def test_verify_v2_same_day_consecutive_shift(self) -> None:
        bad = copy.deepcopy(self.ref_sol)
        eid = bad["D1_morning"][0]
        if eid not in bad["D1_evening"]:
            bad["D1_evening"] = list(bad["D1_evening"]) + [eid]
        res = verify_v2(self.task, wrap_json(bad))
        self.assertFalse(res.passed)
        self.assertTrue(any("consecutive" in r for r in res.reasons))

    def test_verify_v2_max_shifts_exceeded(self) -> None:
        bad = copy.deepcopy(self.ref_sol)
        # Put E1 on every morning shift (5 shifts > max_shifts 3 or 4)
        for d in range(1, self.task.num_days + 1):
            slot = f"D{d}_morning"
            if "E1" not in bad[slot]:
                bad[slot] = list(bad[slot]) + ["E1"]
        res = verify_v2(self.task, wrap_json(bad))
        self.assertFalse(res.passed)
        self.assertTrue(any("max_shifts" in r for r in res.reasons))


if __name__ == "__main__":
    unittest.main()
