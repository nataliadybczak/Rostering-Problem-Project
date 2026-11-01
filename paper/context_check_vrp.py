"""Classify the failed answers of the VRP benchmarks (as paper/context_check.py for rostering).

A failed answer disagrees with the oracle on at least one test solution. If every such solution
also violates another hard constraint of the reference model (R1-R8 without the tested equation,
K1-K6, L1-L3), the answer is "contextual": indistinguishable from the reference inside the full
model on the sample. Otherwise the failure is "genuine".

    uv run python paper/context_check_vrp.py      # writes paper/generated/context_vrp.csv
"""
from __future__ import annotations

import glob
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ortools.sat.python import cp_model  # noqa: E402

from vrp import oracles  # noqa: E402
from vrp.equations import EQUATIONS  # noqa: E402
from vrp.verify import (CHECKS, SOLVED, _compare, _requirements, _solve, empty_model, load_function,  # noqa: E402
                        reference, solutions)


def mismatches(eq_id: str, impl, samples: int = 30, seed: int = 0):
    eq, check = EQUATIONS[eq_id], CHECKS[eq_id]
    inst, base, targets = reference()
    m = empty_model(inst, targets)
    for req in _requirements(eq):
        req.fn(m)
    objective = impl(m)
    outputs = check.outputs(m) if check.outputs else {}
    bad = []
    for s in solutions(inst, base, check, samples, seed, targets):
        expected = check.oracle(inst, s, targets) if check.oracle is oracles.o6 else check.oracle(inst, s)
        if check.kind == "restriction":
            _, status = _solve(m, s)
            if (status in SOLVED) != (not expected):
                bad.append(s)
            continue
        target = objective if check.kind == "objective" else cp_model.LinearExpr.Sum(list(outputs.values()))
        solver, status = _solve(m, s, target)
        if expected is None:
            if status in SOLVED:
                bad.append(s)
            continue
        if status not in SOLVED:
            bad.append(s)
            continue
        if check.kind == "objective":
            if round(solver.ObjectiveValue()) != expected:
                bad.append(s)
            continue
        diffs = _compare(expected, solver, outputs)
        if check.kind == "value" and not diffs:
            solver, _ = _solve(m, s, target, maximize=True)
            diffs = _compare(expected, solver, outputs)
        if diffs:
            bad.append(s)
    return inst, bad


def classify(eq_id: str, path: str) -> dict:
    try:
        impl = load_function(f"{path}:{EQUATIONS[eq_id].fn.__name__}")
        inst, bad = mismatches(eq_id, impl)
    except Exception as exc:                       # the generated code crashes
        return {"class": "error", "detail": type(exc).__name__}
    if not bad:
        return {"class": "pass", "detail": ""}
    admissible = []
    for s in bad:
        others = {k: v for k, v in oracles.check_solution(inst, s).items() if k != eq_id and v}
        if not others:
            admissible.append(s.label)
    if admissible:
        return {"class": "genuine", "detail": f"{len(admissible)}/{len(bad)} admissible: {admissible[0]}"}
    return {"class": "contextual", "detail": f"{len(bad)} mismatches, all on solutions violating other constraints"}


def main() -> None:
    rows = []
    for metrics in sorted(glob.glob(str(ROOT / "runs" / "vrp_benchmark_*" / "metrics.csv"))):
        bench = Path(metrics).parent
        llm = bench.name.rsplit("_", 1)[-1]
        df = pd.read_csv(metrics)
        for r in df[(df.attempt == 1) & (~df.passed.astype(bool))].itertuples():
            cand = bench / f"{r.set}_r{r.repeat}" / r.equation / "attempt_1" / "candidate.py"
            code = cand.read_text() if cand.exists() else ""
            rows.append({"llm": llm, "set": r.set, "repeat": r.repeat, "equation": r.equation, "path": str(cand),
                         "hash": hashlib.sha1(f"{r.equation}\n{code}".encode()).hexdigest() if code else ""})
    failed = pd.DataFrame(rows)
    unique = failed[failed.hash != ""].drop_duplicates("hash")
    print(f"{len(failed)} failed answers, {len(unique)} distinct codes", flush=True)

    def isolated(eq_id: str, path: str) -> dict:
        try:
            proc = subprocess.run([sys.executable, __file__, eq_id, path], capture_output=True, text=True,
                                  timeout=900)
        except subprocess.TimeoutExpired:
            return {"class": "timeout", "detail": ""}
        lines = proc.stdout.strip().splitlines()
        return json.loads(lines[-1]) if proc.returncode == 0 and lines else {"class": "error", "detail": "aborted"}

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {r.hash: pool.submit(isolated, r.equation, r.path) for r in unique.itertuples()}
        verdicts = {h: fut.result() for h, fut in futures.items()}
    failed["class"] = [verdicts.get(h, {"class": "no code"})["class"] for h in failed.hash]
    failed["detail"] = [verdicts.get(h, {"detail": ""})["detail"] for h in failed.hash]
    out = ROOT / "paper" / "generated" / "context_vrp.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    failed.drop(columns=["path"]).to_csv(out, index=False)
    print(failed.groupby(["set", "class"]).size().unstack(fill_value=0))
    print(failed.groupby(["equation", "class"]).size().unstack(fill_value=0))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        print(json.dumps(classify(sys.argv[1], sys.argv[2])))
    else:
        main()
