"""Classify the failed answers of the benchmarks (paper, Sect. "isolated vs. contextual equivalence").

A failed answer disagrees with the oracle on at least one test schedule. If every such schedule
also violates another hard constraint of the reference model (H1-H12, C2, and H9a in pandemic
mode), the answer is indistinguishable from the reference inside the full model on the sample:
it is "contextually equivalent". Otherwise the failure is genuine.

    uv run python paper/context_check.py          # writes paper/generated/context.csv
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

from rostering import oracles  # noqa: E402
from rostering.equations import EQUATIONS  # noqa: E402
from rostering.verify import (CHECKS, SOLVED, _compare, _empty_model, _fix, _requirements, _solve,  # noqa: E402
                              _sum, load_function, schedules)


def mismatches(eq_id: str, impl, samples: int = 30, seed: int = 0) -> list:
    """Schedules on which the implementation disagrees with the oracle (same logic as check_equation)."""
    eq, check = EQUATIONS[eq_id], CHECKS[eq_id]
    m = _empty_model(check.scenario)
    for req in _requirements(eq):
        req.fn(m)
    objective = impl(m)
    outputs = check.outputs(m) if check.outputs else {}
    bad = []
    for a in schedules(m, check, samples, seed):
        expected = check.oracle(m, a)
        _fix(m, a)
        if check.kind == "restriction":
            _, status = _solve(m)
            if (status in SOLVED) != (not expected):
                bad.append(a)
            continue
        target = objective if check.kind == "objective" else _sum(outputs.values())
        solver, status = _solve(m, target)
        if expected is None:
            if status in SOLVED:
                bad.append(a)
            continue
        if status not in SOLVED:
            bad.append(a)
            continue
        if check.kind == "objective":
            if round(solver.ObjectiveValue()) != expected:
                bad.append(a)
            continue
        diffs = _compare(expected, solver, outputs)
        if check.kind == "value" and not diffs:
            solver, status = _solve(m, target, maximize=True)
            diffs = _compare(expected, solver, outputs)
        if diffs:
            bad.append(a)
    return [m, bad]


def classify(eq_id: str, path: str) -> dict:
    try:
        impl = load_function(f"{path}:{EQUATIONS[eq_id].fn.__name__}")
        m, bad = mismatches(eq_id, impl)
    except Exception as exc:                       # the generated code crashes
        return {"class": "error", "detail": f"{type(exc).__name__}"}
    if not bad:
        return {"class": "pass", "detail": ""}
    pandemic = CHECKS[eq_id].scenario == "pandemic"
    admissible = []
    for a in bad:
        violations = oracles.check_schedule(m, a, pandemic=pandemic, allow_hire=True)
        others = {k: v for k, v in violations.items() if k != eq_id and v}
        if not others:
            admissible.append(a.label)
    if admissible:
        return {"class": "genuine", "detail": f"{len(admissible)}/{len(bad)} admissible: {admissible[0]}"}
    return {"class": "contextual", "detail": f"{len(bad)} mismatches, all on schedules violating other constraints"}


def main() -> None:
    rows = []
    for metrics in sorted(glob.glob(str(ROOT / "runs" / "benchmark_*" / "metrics.csv"))):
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
        # one process per answer: generated code may abort the OR-Tools runtime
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
    out = ROOT / "paper" / "generated" / "context.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    failed.drop(columns=["path"]).to_csv(out, index=False)
    print(failed.groupby(["set", "class"]).size().unstack(fill_value=0))
    print(failed[failed["class"] == "contextual"].groupby(["equation", "set"]).size())


if __name__ == "__main__":
    if len(sys.argv) == 3:
        print(json.dumps(classify(sys.argv[1], sys.argv[2])))
    else:
        main()
