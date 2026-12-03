"""Generate LLM trajectories on ShiftGrid using Google AI Studio (Gemini API).

Owner: Phong (Thanh vien 2 — Phan 2: Sinh du lieu).
Uses pure Python stdlib (no pip install required).

Usage:
  1) Copy .env.example -> .env and set GEMINI_API_KEY=...
  2) Pilot run (10 tasks x 4 attempts):
     python -m src.generate --model gemma-3-12b-it --difficulty medium --num-tasks 10 --k 4
  3) Full run (40 tasks x 5 attempts):
     python -m src.generate --model gemma-3-12b-it --difficulty medium --num-tasks 40 --k 5
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.env import ShiftGridEnv
from src.reference_solver import solve_task
from src.schema import END_MARKER, START_MARKER


def load_dotenv(env_path: Path = Path(".env")) -> None:
    """Minimal .env reader so GEMINI_API_KEY can be loaded without extra packages."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def call_gemini(
    prompt: str,
    model: str,
    api_key: str,
    temperature: float = 0.8,
    max_output_tokens: int = 2048,
    max_retries: int = 5,
) -> tuple[str, dict[str, Any]]:
    """Call Gemini generateContent REST API with exponential backoff on 429/5xx."""
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        },
    }
    data = json.dumps(body).encode("utf-8")

    last_err = ""
    for retry in range(max_retries):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            candidates = payload.get("candidates", [])
            if not candidates:
                return "", {"finish_reason": "NO_CANDIDATES", "raw_meta": payload}
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts)
            meta = {
                "finish_reason": candidates[0].get("finishReason", "UNKNOWN"),
                "usage": payload.get("usageMetadata", {}),
            }
            return text, meta
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            last_err = f"HTTP {e.code}: {err_body[:300]}"
            if e.code in (429, 500, 502, 503, 504):
                wait = min(30.0, 2.0 ** (retry + 1))
                print(f"  [retry {retry + 1}/{max_retries}] {e.code} -> sleeping {wait:.1f}s")
                time.sleep(wait)
                continue
            raise RuntimeError(last_err) from e
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = f"Network error: {e}"
            wait = min(20.0, 2.0 ** (retry + 1))
            print(f"  [retry {retry + 1}/{max_retries}] {last_err} -> sleeping {wait:.1f}s")
            time.sleep(wait)

    return "", {"finish_reason": "API_ERROR", "error": last_err}


def load_existing_keys(output_path: Path) -> set[tuple[int, int]]:
    """Support resuming interrupted runs without duplicating (seed, attempt)."""
    done: set[tuple[int, int]] = set()
    if not output_path.exists():
        return done
    with output_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                done.add((int(rec["seed"]), int(rec["attempt"])))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
    return done


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Generate ShiftGrid trajectories with Gemini API.")
    parser.add_argument(
        "--model",
        default="gemma-3-12b-it",
        help="Gemini/Gemma model ID (e.g., gemma-3-12b-it, gemini-2.5-flash-lite, gemini-2.5-flash)",
    )
    parser.add_argument("--difficulty", default="medium", choices=["easy", "medium", "hard"])
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--num-tasks", type=int, default=10)
    parser.add_argument("--k", type=int, default=4, help="Number of attempts per task")
    parser.add_argument("--temperature", type=float, default=0.8)
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--delay", type=float, default=2.2, help="Seconds between API requests")
    parser.add_argument("--output", default="data/raw_runs.jsonl")
    parser.add_argument(
        "--dry-run-reference",
        action="store_true",
        help="Offline smoke test using reference_solver (no API key needed)",
    )
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not args.dry_run_reference and not api_key:
        raise SystemExit(
            "ERROR: GEMINI_API_KEY not found.\n"
            "Create a .env file (copy from .env.example) or set $env:GEMINI_API_KEY in PowerShell."
        )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    already_done = load_existing_keys(out_path)

    env = ShiftGridEnv(difficulty=args.difficulty)
    total_target = args.num_tasks * args.k
    completed = 0

    print(
        f"Starting generation: model={args.model} | difficulty={args.difficulty} | "
        f"tasks={args.num_tasks} (seeds {args.start_seed}..{args.start_seed + args.num_tasks - 1}) | "
        f"k={args.k} | total={total_target} | already_done={len(already_done)}"
    )

    with out_path.open("a", encoding="utf-8") as fout:
        for seed in range(args.start_seed, args.start_seed + args.num_tasks):
            obs = env.reset(seed=seed, ensure_solvable=True)
            assert env.task is not None
            prompt = obs["prompt"]

            for attempt in range(args.k):
                if (seed, attempt) in already_done:
                    completed += 1
                    continue

                t0 = time.time()
                if args.dry_run_reference:
                    sol = solve_task(env.task)
                    raw_text = f"Reference solver:\n{START_MARKER}\n{json.dumps(sol)}\n{END_MARKER}"
                    meta: dict[str, Any] = {"finish_reason": "DRY_RUN_REFERENCE"}
                else:
                    raw_text, meta = call_gemini(
                        prompt=prompt,
                        model=args.model,
                        api_key=api_key,
                        temperature=args.temperature,
                        max_output_tokens=args.max_tokens,
                    )
                latency = round(time.time() - t0, 2)

                record = {
                    "seed": seed,
                    "attempt": attempt,
                    "difficulty": args.difficulty,
                    "model": "reference_solver_dry_run" if args.dry_run_reference else args.model,
                    "temperature": args.temperature,
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "latency_sec": latency,
                    "task": env.task.to_dict(),
                    "prompt": prompt,
                    "raw_response": raw_text,
                    "api_meta": meta,
                }
                fout.write(json.dumps(record, ensure_ascii=False) + "\n")
                fout.flush()

                completed += 1
                print(
                    f"[{completed}/{total_target}] seed={seed} attempt={attempt} "
                    f"len={len(raw_text)} latency={latency}s finish={meta.get('finish_reason')}"
                )
                if not args.dry_run_reference and args.delay > 0:
                    time.sleep(args.delay)

    print(f"Done! Saved raw runs to {out_path}")


if __name__ == "__main__":
    main()
