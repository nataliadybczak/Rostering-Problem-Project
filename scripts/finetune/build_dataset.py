"""Training data for a LoRA fine-tune of a local model, one case held out.

    uv run python scripts/finetune/build_dataset.py --train-case rostering   # evaluated on vrp
    uv run python scripts/finetune/build_dataset.py --train-case vrp         # evaluated on rostering
    uv run python scripts/finetune/build_dataset.py --train-case rostering vrp   # evaluated on ar

Examples are (system prompt, equation prompt) -> answer taken from the Claude benchmarks of the
training case(s) (all prompt levels, first attempts) whose answer passed the verification, i.e.
verified distillation. The test case never appears in the data. A few equations of every training
case are held out completely as the validation set. Output: finetune/data/<train-cases joined
by "+">/{train,valid}.jsonl in the chat format of mlx_lm.lora, plus stats.json.
"""
from __future__ import annotations

import argparse
import glob
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAUDE = ("haiku", "sonnet", "opus")
PATTERN = {"rostering": "benchmark_*_claude-cli_*", "vrp": "vrp_benchmark_*_claude-cli_*",
           "ar": "ar_benchmark_*_claude-cli_*"}
VALID = {"rostering": ["H6", "D3", "F2", "U1", "O1b"], "vrp": ["R7", "K5", "D3", "O5"], "ar": ["R3", "O2"]}


def examples(case: str) -> list[dict]:
    out, seen = [], set()
    for bench in sorted(glob.glob(str(ROOT / "runs" / PATTERN[case]))):
        if Path(bench).name.rsplit("_", 1)[-1] not in CLAUDE:
            continue
        for run_dir in sorted(Path(bench).glob("s*_r*")):
            system = (run_dir / "system.md").read_text().strip()
            for attempt in sorted(run_dir.glob("*/attempt_1")):
                verdict = attempt / "verify.json"
                candidate = attempt / "candidate.py"
                if not (verdict.exists() and candidate.exists() and json.loads(verdict.read_text()).get("passed")):
                    continue
                prompt = (attempt / "prompt.md").read_text().strip()
                code = candidate.read_text().strip()
                key = (prompt, code)
                if key in seen:
                    continue
                seen.add(key)
                out.append({"case": case, "equation": attempt.parent.name, "set": run_dir.name.rsplit("_r", 1)[0],
                            "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt},
                                         {"role": "assistant", "content": f"```python\n{code}\n```"}]})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train-case", choices=sorted(PATTERN), nargs="+", required=True)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    cases = sorted(set(args.train_case))
    data = [d for c in cases for d in examples(c)]
    random.Random(args.seed).shuffle(data)
    held = lambda d: d["equation"] in VALID[d["case"]]
    train = [d for d in data if not held(d)]
    valid = [d for d in data if held(d)]
    out = ROOT / "finetune" / "data" / "+".join(cases)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("valid", valid)):
        with open(out / f"{name}.jsonl", "w") as f:
            for r in rows:
                f.write(json.dumps({"messages": r["messages"]}, ensure_ascii=False) + "\n")
    stats = {"train_cases": cases, "test_cases": sorted(set(PATTERN) - set(cases)),
             "train": len(train), "valid": len(valid),
             "valid_equations": {c: VALID[c] for c in cases},
             "equations": len({(d["case"], d["equation"]) for d in data}),
             "per_case": {c: sum(d["case"] == c for d in train) for c in cases},
             "per_set": {s: sum(d["set"] == s for d in train) for s in sorted({d["set"] for d in data})}}
    (out / "stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
