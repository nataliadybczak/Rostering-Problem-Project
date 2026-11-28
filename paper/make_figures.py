"""Figures and LaTeX tables of the paper from the benchmark runs in runs/benchmark_*/metrics.csv.

    uv run --with matplotlib python paper/make_figures.py

Writes paper/figures/*.pdf and paper/generated/*.tex (numbers quoted in the text are printed).
"""
from __future__ import annotations

import glob
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "paper" / "figures"
GEN = ROOT / "paper" / "generated"
SETS = ["s0_name", "s1_intent", "s2_rules", "s3_spec", "s4_formal"]
SET_LABELS = ["L0\nname", "L1\nintent", "L2\nrules", "L3\nspec", "L4\nformal"]
LLMS = ["haiku", "sonnet", "opus"]
LLM_LABELS = {"haiku": "Claude Haiku", "sonnet": "Claude Sonnet", "opus": "Claude Opus"}
COLORS = {"haiku": "#4C9F70", "sonnet": "#3A6EA5", "opus": "#B5543C"}
MARKERS = {"haiku": "s", "sonnet": "o", "opus": "^"}

plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
                     "legend.fontsize": 7, "xtick.labelsize": 7, "ytick.labelsize": 7, "pdf.fonttype": 42})


def load() -> pd.DataFrame:
    frames = []
    for path in sorted(glob.glob(str(ROOT / "runs" / "benchmark_*" / "metrics.csv"))):
        df = pd.read_csv(path)
        df["llm"] = Path(path).parent.name.rsplit("_", 1)[-1]
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df = df[df.llm.isin(LLMS) & (df.attempt == 1)]          # Claude models only (local models compared apart)
    df["passed"] = df.passed.astype(bool)
    return df


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def fig_pass_rate(df: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(4.8, 1.9), gridspec_kw={"width_ratios": [1.15, 1]})
    ax = axes[0]
    xs = range(len(SETS))
    for i, llm in enumerate(LLMS):
        rates, lo, hi = [], [], []
        for s in SETS:
            sel = df[(df.llm == llm) & (df.set == s)]
            k, n = int(sel.passed.sum()), len(sel)
            a, b = wilson(k, n)
            rates.append(k / n)
            lo.append(k / n - a)
            hi.append(b - k / n)
        offset = (i - 1) * 0.08
        ax.errorbar([x + offset for x in xs], rates, yerr=[lo, hi], color=COLORS[llm], marker=MARKERS[llm],
                    markersize=3.5, linewidth=1, capsize=1.5, label=LLM_LABELS[llm])
    ax.set_xticks(list(xs), SET_LABELS)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("equations verified")
    ax.set_title("(a) pass rate (95% Wilson CI)")
    ax.grid(axis="y", linewidth=0.3)
    ax.legend(loc="lower right", frameon=False)

    ax = axes[1]
    groups = [("restriction", "restrictions"), ("value", "definitions"), ("minimum", "slack minima"),
              ("objective", "objectives")]
    styles = ["-", "--", "-.", ":"]
    for (check, label), style in zip(groups, styles):
        rates = [df[(df.set == s) & (df.check == check)].passed.mean() for s in SETS]
        ax.plot(list(xs), rates, style, color="black", linewidth=1, marker=".", label=label)
    ax.set_xticks(list(xs), SET_LABELS)
    ax.set_ylim(0, 1.05)
    ax.set_title("(b) by kind of check (all models)")
    ax.grid(axis="y", linewidth=0.3)
    ax.legend(loc="lower right", frameon=False)
    fig.tight_layout(pad=0.3)
    fig.savefig(FIG / "pass_rate.pdf")
    plt.close(fig)


def fig_heatmap(df: pd.DataFrame, order: list[str]) -> None:
    mat = df.groupby(["equation", "set"]).passed.sum().unstack()[SETS].reindex(order)
    fig, ax = plt.subplots(figsize=(4.8, 1.75))
    im = ax.imshow(mat.T.values, cmap="Greys", vmin=0, vmax=9, aspect="auto")
    ax.set_yticks(range(len(SETS)), [s.replace("\n", " ") for s in SET_LABELS])
    ax.set_xticks(range(len(order)), order, rotation=90)
    for (j, i), v in pd.DataFrame(mat.T.values).stack().items():
        ax.text(i, j, int(v), ha="center", va="center", fontsize=5.2, color="white" if v > 5 else "black")
    ax.tick_params(length=0)
    cbar = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
    cbar.set_ticks([0, 3, 6, 9])
    cbar.ax.tick_params(labelsize=6)
    fig.tight_layout(pad=0.3)
    fig.savefig(FIG / "heatmap.pdf")
    plt.close(fig)


def fig_information(df: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(4.8, 1.8))
    per = df.groupby(["set", "equation"]).agg(words=("description_words", "first"),
                                               agreement=("agreement", "mean"),
                                               passed=("passed", "mean")).reset_index()
    ax = axes[0]
    for s, marker in zip(SETS, ["x", "+", "o", "s", "^"]):
        sel = per[per.set == s]
        ax.scatter(sel.words, sel.agreement, s=7, marker=marker, linewidths=0.6,
                   facecolors="none" if marker in "os^" else None, edgecolors="black" if marker in "os^" else None,
                   color="black" if marker not in "os^" else None, label=s.split("_")[0].replace("s", "L"))
    ax.set_xscale("log")
    ax.set_xlabel("words in the equation description")
    ax.set_ylabel("behavioural agreement")
    ax.set_title("(a) description length vs. agreement")
    ax.legend(frameon=False, ncol=1, loc="lower right", handletextpad=0.1)
    ax.grid(linewidth=0.3)

    ax = axes[1]
    data = [df[(df.set == s)].agreement.values for s in SETS]
    ax.tick_params(labelleft=False)
    ax.boxplot(data, widths=0.5, flierprops={"markersize": 2}, medianprops={"color": "black"})
    ax.set_xticks(range(1, len(SETS) + 1), [lab.split("\n")[0] for lab in SET_LABELS])
    ax.set_title("(b) agreement per answer")
    ax.set_ylim(-0.03, 1.03)
    ax.grid(axis="y", linewidth=0.3)
    fig.tight_layout(pad=0.3)
    fig.savefig(FIG / "information.pdf")
    plt.close(fig)


def tex_table_rates(df: pd.DataFrame) -> str:
    lines = []
    for llm in LLMS:
        cells = []
        for s in SETS:
            sel = df[(df.llm == llm) & (df.set == s)]
            cells.append(f"{100 * sel.passed.mean():.1f}")
        agree = [f"{df[(df.llm == llm) & (df.set == s)].agreement.mean():.3f}" for s in SETS]
        lines.append(f"{LLM_LABELS[llm]} & " + " & ".join(cells) + r" \\")
        lines.append(r"\quad agreement & " + " & ".join(agree) + r" \\")
    pooled = [f"{100 * df[df.set == s].passed.mean():.1f}" for s in SETS]
    lines.append(r"\midrule")
    lines.append("All models & " + " & ".join(pooled) + r" \\")
    words = [f"{df[df.set == s].description_words.mean():.1f}" for s in SETS]
    cos = [f"{df[df.set == s].description_cosine_formal.mean():.2f}" for s in SETS]
    lines.append(r"\midrule")
    lines.append("Words per description & " + " & ".join(words) + r" \\")
    lines.append(r"Cosine to formal statement & " + " & ".join(cos) + r" \\")
    return "\n".join(lines) + "\n"


def minimal_levels(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (llm, eq), sel in df.groupby(["llm", "equation"]):
        level = None
        for i, s in enumerate(SETS):
            if all(sel[sel.set == t].passed.all() for t in SETS[i:]):
                level = i
                break
        rows.append({"llm": llm, "equation": eq, "level": level})
    return pd.DataFrame(rows)


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    GEN.mkdir(parents=True, exist_ok=True)
    df = load()
    order = ["H1", "H2", "H3", "H4", "H5", "H6", "H7", "H8", "H9", "H9a", "H10a", "H10b", "H11", "H12", "H13",
             "HP1", "C1", "C2", "D1", "D2a", "D2b", "D3", "S1", "F1", "F2", "F3", "F4", "U1", "U2",
             "O1", "O1b", "O2", "O3"]
    fig_pass_rate(df)
    fig_heatmap(df, order)
    fig_information(df)
    (GEN / "rates.tex").write_text(tex_table_rates(df))

    levels = minimal_levels(df)
    counts = levels.assign(level=levels.level.fillna(5).astype(int)).groupby(["llm", "level"]).size().unstack(
        fill_value=0)
    print("answers:", len(df), "per model:", df.groupby("llm").size().to_dict())
    g = df.groupby(["llm", "set", "equation"]).passed.agg(["sum", "count"])
    print("repeat-consistent cells:", round(((g["sum"] == 0) | (g["sum"] == g["count"])).mean(), 3))
    print("minimal reliable level (5 = never):\n", counts)
    print("pass by group:\n", df.groupby(["set", "group"]).passed.mean().unstack().round(3))
    print("pass by check:\n", df.groupby(["set", "check"]).passed.mean().unstack().round(3))
    print("cosine lexical/structural by passed:\n",
          df.groupby("passed")[["code_cosine_lexical", "code_cosine_structural"]].mean().round(3))
    print("corr(passed, .):\n", df[["passed", "agreement", "code_cosine_lexical", "code_cosine_structural",
                                     "description_words", "description_cosine_formal"]].astype(float)
          .corr()["passed"].round(2))
    print("seconds per call:", df.groupby("llm").seconds_model.mean().round(1).to_dict())

    context = GEN / "context.csv"                # written by paper/context_check.py
    if context.exists():
        cls = pd.read_csv(context)[["llm", "set", "repeat", "equation", "class"]]
        df = df.merge(cls, on=["llm", "set", "repeat", "equation"], how="left")
        df["class"] = df["class"].fillna("pass")
        print("failure classes:\n", df[df["class"] != "pass"].groupby(["set", "class"]).size().unstack(fill_value=0))
        ctx = df["class"].isin(["pass", "contextual"])
        print("context-aware pass rate:\n", (100 * ctx.groupby([df.llm, df.set]).mean()).round(1).unstack())
        print("pooled:", (100 * ctx.groupby(df.set).mean()).round(1).to_dict())


if __name__ == "__main__":
    main()
