"""Export a random balanced sample of PASS & FAIL runs for manual spot-checking.

Helps verify human-verifier agreement (e.g. "29/30 samples agreed with verifier v2").
Owner: Do Ly Hoang Nam (TV1) — used jointly with Phong (TV2) after data generation.

Run:
  python -m src.spot_check --kept data/dataset_kept.jsonl --rejected data/dataset_rejected.jsonl --n 20
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a manual spot-check markdown sheet.")
    parser.add_argument("--kept", default="data/dataset_kept.jsonl")
    parser.add_argument("--rejected", default="data/dataset_rejected.jsonl")
    parser.add_argument("--n", type=int, default=20, help="Total samples to draw (half PASS, half FAIL)")
    parser.add_argument("--seed", type=int, default=19, help="Random seed for reproducible sampling")
    parser.add_argument("--output", default="data/spot_check_sheet.md")
    args = parser.parse_args()

    kept = load_jsonl(Path(args.kept))
    rejected = load_jsonl(Path(args.rejected))

    if not kept and not rejected:
        raise SystemExit(
            f"ERROR: No records found in {args.kept} or {args.rejected}. Run evaluate_filter.py first."
        )

    rng = random.Random(args.seed)
    n_pass = min(len(kept), args.n // 2)
    n_fail = min(len(rejected), args.n - n_pass)
    # Top up from the other pool if one side is smaller
    if n_pass + n_fail < args.n:
        if len(kept) > n_pass:
            n_pass = min(len(kept), args.n - n_fail)
        elif len(rejected) > n_fail:
            n_fail = min(len(rejected), args.n - n_pass)

    sample = rng.sample(kept, n_pass) + rng.sample(rejected, n_fail)
    rng.shuffle(sample)

    lines: list[str] = [
        "# ShiftGrid Manual Spot-Check Sheet",
        "",
        f"- Sampling seed: `{args.seed}` | Drawn: **{len(sample)}** samples ({n_pass} PASS, {n_fail} FAIL)",
        "- Hướng dẫn: Kiểm từng mẫu bên dưới và đánh dấu `[x]` nếu đồng ý với kết luận của `verify_v2`.",
        "",
    ]

    for idx, row in enumerate(sample, start=1):
        v2 = row.get("verify_v2", {})
        verdict = "PASS" if v2.get("passed") else f"FAIL ({v2.get('reason_code')})"
        sched_str = json.dumps(row.get("parsed_schedule"), ensure_ascii=False)
        reasons = v2.get("reasons", [])
        lines.extend(
            [
                f"## Sample {idx:02d} — seed={row.get('seed')} attempt={row.get('attempt')} | Verifier v2: `{verdict}`",
                "",
                "- [ ] Đồng ý với verifier v2 (ghi chú nếu lệch: `...`)",
                f"- **Parsed schedule:** `{sched_str}`",
                f"- **Reasons:** {reasons if reasons else '[]'}",
                "",
                "<details><summary>Xem prompt & raw response</summary>",
                "",
                "```text",
                str(row.get("prompt", "")).strip(),
                "```",
                "",
                "```text",
                str(row.get("raw_response", "")).strip()[:1500],
                "```",
                "",
                "</details>",
                "",
            ]
        )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(sample)} samples ({n_pass} PASS, {n_fail} FAIL) to {out_path}")


if __name__ == "__main__":
    main()
