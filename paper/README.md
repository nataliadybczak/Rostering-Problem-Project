# Paper: equation-level reconstruction of the rostering model from graded prompts

LNCS manuscript (`llncs` class, `splncs04` bibliography style).

| File | Content |
|---|---|
| `main.tex` | the paper; `\anonymoustrue` hides the authors for double-blind review |
| `references.bib` | references (check volumes and pages before submission) |
| `make_figures.py` | figures (`figures/`) and the rate table (`generated/rates.tex`) from `runs/benchmark_*/metrics.csv` |
| `context_check.py` | re-checks every failing answer: crash / genuine / equivalent in the context of the other hard constraints (`generated/context.csv`) |

```bash
uv run python paper/context_check.py                          # ~1 min, 8 processes
uv run --with matplotlib python paper/make_figures.py         # prints every number quoted in the text
cd paper && latexmk -pdf main.tex
```

The numbers in the text come from the three benchmarks in `runs/` (Claude Haiku, Sonnet, Opus;
14-15 October 2026). Open points are marked `\todo{...}` (red in the PDF).
