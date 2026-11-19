"""Case studies sharing the prompt pipeline: hospital rostering (default), parcel-locker routing
and aircraft recovery.

``use_case("vrp")`` points rostering.prompting, rostering.report and rostering.similarity at the
equations, checks, verifier and prompts of the vrp package (prompts/vrp/). The modules read
these names at call time, so the switch applies to everything run afterwards in the process.
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path

from .config import BASE_DIR

CASES = {
    "rostering": {"equations": "rostering.equations", "verify": "rostering.verify", "model": "rostering.model",
                  "prompts": BASE_DIR / "prompts", "bench_prefix": "benchmark"},
    "vrp": {"equations": "vrp.equations", "verify": "vrp.verify", "model": "vrp.model",
            "prompts": BASE_DIR / "prompts" / "vrp", "bench_prefix": "vrp_benchmark"},
    "ar": {"equations": "ar.equations", "verify": "ar.verify", "model": "ar.model",
           "prompts": BASE_DIR / "prompts" / "ar", "bench_prefix": "ar_benchmark"},
}

VRP_OUTPUTS = {
    "service": "`m.service[u]`",
    "dur": "`m.dur[v]`",
    "redir": "`m.redir`",
    "ot": "`m.ot[v]`",
    "objectives": '`m.objectives["O1"]` ... `m.objectives["O5"]`',
}

_current = "rostering"


def current() -> str:
    return _current


def use_case(name: str, *extra) -> None:
    """Switch the case; ``extra`` are further copies of rostering.prompting (e.g. ``__main__``)."""
    global _current
    if name not in CASES:
        raise SystemExit(f"unknown case {name!r}; available: {', '.join(CASES)}")
    if name == _current:
        return
    spec = CASES[name]
    eqs = importlib.import_module(spec["equations"])
    ver = importlib.import_module(spec["verify"])
    mdl = importlib.import_module(spec["model"])
    from . import prompting, report, similarity

    for mod in {id(m): m for m in (prompting, *extra)}.values():
        mod.EQUATIONS, mod.CONSTRAINTS, mod.OBJECTIVES = eqs.EQUATIONS, eqs.CONSTRAINTS, eqs.OBJECTIVES
        mod.CHECKS = ver.CHECKS
        mod.ORDER = [eq.id for eq in eqs.CONSTRAINTS + eqs.OBJECTIVES]
        mod.PROMPTS_DIR = spec["prompts"]
        mod.SETS_DIR = spec["prompts"] / "sets"
        mod.VERIFY_MODULE = spec["verify"]
        mod.BENCH_PREFIX = spec["bench_prefix"]
        if name == "vrp":
            mod.OUTPUT_DESCRIPTIONS = VRP_OUTPUTS
    report.EQUATIONS, report.CHECKS = eqs.EQUATIONS, ver.CHECKS
    similarity.EQUATIONS, similarity.equations, similarity.model = eqs.EQUATIONS, eqs, mdl
    similarity.reference_source.cache_clear()
    _current = name


def case_of(path: Path) -> str:
    """Case recorded in the config.json of a run or benchmark (rostering if absent)."""
    config = Path(path) / "config.json"
    if config.exists():
        return json.loads(config.read_text()).get("case", "rostering")
    return "rostering"
