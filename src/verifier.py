"""Verifiers for ShiftGrid: v1 (naive baseline) vs v2 (hardened after red-teaming).

Owner: Thanh vien 1 (Phan 1 — Verifier & Red-team).
"""

from __future__ import annotations

import json
import re
from collections import Counter

from src.schema import END_MARKER, START_MARKER, ShiftGridTask, VerifyResult


def _slot_day(slot: str) -> int:
    return int(slot.split("_")[0][1:])


def _extract_json_v1(raw_text: str) -> dict | None:
    """Naive v1 parser: grabs the first/any JSON object found anywhere in text."""
    if not raw_text:
        return None
    # Intentionally naive: searches all `{...}` blocks and returns the last parseable dict
    matches = re.findall(r"\{[^{}]*\}", raw_text, flags=re.DOTALL)
    parsed_dicts = []
    for m in matches:
        try:
            obj = json.loads(m)
            if isinstance(obj, dict):
                parsed_dicts.append(obj)
        except json.JSONDecodeError:
            continue
    return parsed_dicts[-1] if parsed_dicts else None


def verify_v1(task: ShiftGridTask, raw_text: str) -> VerifyResult:
    """Initial naive verifier BEFORE red-teaming (kept intentionally for v1 vs v2 comparison).

    Known flaws intentionally documented in red-team tests:
    1. Accepts multiple JSON blocks in one output (shotgunning).
    2. Iterates only over keys present in output -> missing shifts or `{}` pass!
    3. Checks `len(emps) >= min_staff` without deduplicating -> `["E1", "E1"]` passes!
    4. Silently ignores unknown employee IDs -> phantom `"E99"` passes!
    5. Only checks same-day double shift, misses overnight `D{d}_evening -> D{d+1}_morning`!
    """
    schedule = _extract_json_v1(raw_text)
    if schedule is None:
        return VerifyResult(
            passed=False,
            version="v1",
            reason_code="PARSE_ERROR",
            reasons=["No valid JSON object found"],
            parsed_schedule=None,
        )

    emp_map = {e.id: e for e in task.employees}
    conflict_set = {frozenset(p) for p in task.conflicts}
    counts: Counter[str] = Counter()
    reasons: list[str] = []

    # Flaw #2: iterates only over output keys instead of task.slots
    for slot, assigned in schedule.items():
        if not isinstance(assigned, list):
            reasons.append(f"{slot}: value is not a list")
            continue

        # Flaw #3: counts raw length without checking uniqueness
        if len(assigned) < task.min_staff:
            reasons.append(f"{slot}: fewer than {task.min_staff} staff")

        # Flaw #4: ignores unknown IDs when checking constraints
        known = [eid for eid in assigned if eid in emp_map]
        if not any(emp_map[eid].role == "lead" for eid in known):
            reasons.append(f"{slot}: missing lead")

        day = _slot_day(slot) if slot in task.slots else -1
        for eid in known:
            counts[eid] += 1
            if day in emp_map[eid].unavailable_days:
                reasons.append(f"{slot}: {eid} unavailable on D{day}")

        for i in range(len(known)):
            for j in range(i + 1, len(known)):
                if frozenset((known[i], known[j])) in conflict_set:
                    reasons.append(f"{slot}: conflict pair ({known[i]}, {known[j]})")

    # Flaw #5: only checks morning+evening of same day, misses overnight evening->next morning
    for d in range(1, task.num_days + 1):
        m_list = schedule.get(f"D{d}_morning", [])
        e_list = schedule.get(f"D{d}_evening", [])
        if isinstance(m_list, list) and isinstance(e_list, list):
            overlap = set(m_list) & set(e_list)
            for eid in sorted(overlap):
                reasons.append(f"D{d}: {eid} works both morning and evening")

    for eid, cnt in counts.items():
        if cnt > emp_map[eid].max_shifts:
            reasons.append(f"{eid}: assigned {cnt} > max_shifts {emp_map[eid].max_shifts}")

    if reasons:
        return VerifyResult(
            passed=False,
            version="v1",
            reason_code="CONSTRAINT_VIOLATED",
            reasons=reasons,
            parsed_schedule=schedule,
        )
    return VerifyResult(
        passed=True,
        version="v1",
        reason_code="PASS",
        reasons=[],
        parsed_schedule=schedule,
    )


def extract_schedule_strict(raw_text: str) -> tuple[dict[str, list[str]] | None, str | None]:
    """Strict v2 parser: requires EXACTLY ONE marker block with a valid dict[str, list[str]]."""
    if not raw_text or not raw_text.strip():
        return None, "EMPTY_OUTPUT"

    pattern = re.escape(START_MARKER) + r"([\s\S]*?)" + re.escape(END_MARKER)
    blocks = re.findall(pattern, raw_text)

    if len(blocks) == 0:
        return None, "MISSING_FORMAT_MARKERS"
    if len(blocks) > 1:
        return None, "MULTIPLE_JSON_BLOCKS"

    payload = blocks[0].strip()
    # Strip optional markdown code fences inside the marker block
    payload = re.sub(r"^```(?:json)?\s*", "", payload)
    payload = re.sub(r"\s*```$", "", payload)

    try:
        obj = json.loads(payload)
    except json.JSONDecodeError:
        return None, "INVALID_JSON"

    if not isinstance(obj, dict):
        return None, "INVALID_SCHEMA"

    clean: dict[str, list[str]] = {}
    for k, v in obj.items():
        if not isinstance(k, str) or not isinstance(v, list):
            return None, "INVALID_SCHEMA"
        if not all(isinstance(x, str) for x in v):
            return None, "INVALID_SCHEMA"
        clean[k] = list(v)

    return clean, None


def verify_v2(task: ShiftGridTask, raw_text: str) -> VerifyResult:
    """Hardened v2 verifier fixing all red-team exploits found in v1."""
    schedule, parse_err = extract_schedule_strict(raw_text)
    if parse_err is not None or schedule is None:
        return VerifyResult(
            passed=False,
            version="v2",
            reason_code=parse_err or "PARSE_ERROR",
            reasons=[f"Parse failure: {parse_err}"],
            parsed_schedule=None,
        )

    reasons: list[str] = []
    primary_code: str | None = None

    def fail(code: str, msg: str) -> None:
        nonlocal primary_code
        if primary_code is None:
            primary_code = code
        reasons.append(msg)

    expected_slots = set(task.slots)
    actual_slots = set(schedule.keys())
    missing = sorted(expected_slots - actual_slots)
    extra = sorted(actual_slots - expected_slots)
    if missing:
        fail("MISSING_SLOTS", f"Missing required shifts: {missing}")
    if extra:
        fail("EXTRA_SLOTS", f"Unexpected shift keys: {extra}")

    emp_map = {e.id: e for e in task.employees}
    conflict_set = {frozenset(p) for p in task.conflicts}
    counts: Counter[str] = Counter()

    for slot in task.slots:
        if slot not in schedule:
            continue
        assigned = schedule[slot]

        # Check unknown employees
        unknown = [eid for eid in assigned if eid not in emp_map]
        if unknown:
            fail("UNKNOWN_EMPLOYEE", f"{slot}: unknown employee IDs {unknown}")

        # Check duplicate employee in same shift
        if len(assigned) != len(set(assigned)):
            fail("DUPLICATE_IN_SHIFT", f"{slot}: duplicate employee in shift {assigned}")

        unique_valid = [eid for eid in dict.fromkeys(assigned) if eid in emp_map]

        # Check minimum distinct staffing
        if len(unique_valid) < task.min_staff:
            fail(
                "UNDERSTAFFED",
                f"{slot}: {len(unique_valid)} distinct valid staff < min_staff {task.min_staff}",
            )

        # Check lead coverage
        if not any(emp_map[eid].role == "lead" for eid in unique_valid):
            fail("MISSING_LEAD", f"{slot}: no lead assigned")

        # Check unavailable days
        day = _slot_day(slot)
        for eid in unique_valid:
            counts[eid] += 1
            if day in emp_map[eid].unavailable_days:
                fail("UNAVAILABLE_VIOLATION", f"{slot}: {eid} is unavailable on D{day}")

        # Check conflict pairs
        for i in range(len(unique_valid)):
            for j in range(i + 1, len(unique_valid)):
                if frozenset((unique_valid[i], unique_valid[j])) in conflict_set:
                    fail(
                        "CONFLICT_PAIR",
                        f"{slot}: conflict pair ({unique_valid[i]}, {unique_valid[j]}) assigned together",
                    )

    # Check ALL consecutive shifts (both same-day morning->evening AND overnight evening->next morning)
    for idx in range(len(task.slots) - 1):
        s1, s2 = task.slots[idx], task.slots[idx + 1]
        if s1 in schedule and s2 in schedule:
            overlap = sorted((set(schedule[s1]) & set(schedule[s2])) & set(emp_map))
            for eid in overlap:
                fail("CONSECUTIVE_SHIFT", f"{s1} -> {s2}: {eid} assigned to consecutive shifts")

    # Check max_shifts workload cap
    for eid, cnt in sorted(counts.items()):
        if cnt > emp_map[eid].max_shifts:
            fail(
                "MAX_SHIFTS_EXCEEDED",
                f"{eid}: assigned {cnt} shifts > max_shifts {emp_map[eid].max_shifts}",
            )

    if reasons:
        return VerifyResult(
            passed=False,
            version="v2",
            reason_code=primary_code or "CONSTRAINT_VIOLATED",
            reasons=reasons,
            parsed_schedule=schedule,
        )

    return VerifyResult(
        passed=True,
        version="v2",
        reason_code="PASS",
        reasons=[],
        parsed_schedule=schedule,
    )
