"""The README figures, each in a light and a dark version (GitHub shows the one matching the viewer's theme).

    python scripts/readme_figures.py                    -> docs/img/readme-<name>-{light,dark}.png
    python scripts/readme_figures.py run1.json run2.json run3.json   pools the answers of several eval runs

Reads data/eval-results.json, which `python scripts/eval.py` writes. data/ is git-ignored, so a fresh clone
needs an evaluation run first (it uses API quota). This script makes no model calls. Needs matplotlib, which
is not in requirements.txt. One story per figure:
  retrieval  recall@k by search mode: the knowledge graph adds nothing measurable over vector search
  outcomes   where the answers go, for answerable and must-refuse questions; wrong answers stand out
  kinds      the same outcomes per question kind: wrong answers cluster in eligibility and not-in-docs
"""
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "img"
RESULTS = ROOT / "data" / "eval-results.json"

# Same palette as Huntsama/brussels-transit-ml: ours = blue, reference / warning = orange, neutral gray
THEMES = {
    "light": dict(surface="#fcfcfb", text="#0b0b0b", text2="#52514e", muted="#8a8984", grid="#e6e5e0",
                  ours="#2a78d6", ref="#eb6834", base="#b9b8b2", on_ours="#ffffff", on_ref="#ffffff",
                  on_base="#0b0b0b"),
    "dark": dict(surface="#1a1a19", text="#f0efec", text2="#c3c2b7", muted="#8f8e88", grid="#2e2e2c",
                 ours="#3987e5", ref="#d95926", base="#5c5b57", on_ours="#ffffff", on_ref="#ffffff",
                 on_base="#f0efec"),
}

MODES = [  # eval.py mode -> label used in the app and in docs/EVAL.md
    ("vector", "Meaning only (vector)"),
    ("hybrid", "Everything (vector + graph + keywords)"),
    ("graph", "Graph + meaning"),
    ("lexical", "Keywords only (BM25)"),
]


def style(t):
    plt.rcParams.update({
        "figure.facecolor": t["surface"], "axes.facecolor": t["surface"], "savefig.facecolor": t["surface"],
        "text.color": t["text"], "axes.labelcolor": t["text2"], "xtick.color": t["text2"], "ytick.color": t["text2"],
        "axes.edgecolor": t["grid"], "axes.grid": False, "font.size": 10.5, "font.family": "DejaVu Sans",
        "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 13, "axes.titleweight": "bold",
        "axes.titlelocation": "left", "axes.titlepad": 26,
    })


def subtitle(ax, text, t):
    ax.text(0, 1.02, text, transform=ax.transAxes, color=t["text2"], fontsize=10, va="bottom")


def save(fig, name, theme):
    IMG.mkdir(parents=True, exist_ok=True)
    fig.savefig(IMG / f"readme-{name}-{theme}.png", dpi=160, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)


def retrieval(d, t, theme):
    by_mode = {r["mode"]: r for r in d["retrieval"]}
    ks = [1, 3, 6]
    look = {"vector": (t["ref"], "-", 2), "hybrid": (t["ours"], "-", 2.2),
            "graph": (t["muted"], (0, (4, 2)), 1.5), "lexical": (t["base"], "-", 1.5)}
    # label y positions at k=6 (in %), nudged apart where the lines end close together
    label_y = {"vector": 97.5, "hybrid": 92.5, "graph": 87.5, "lexical": None}
    fig, ax = plt.subplots(figsize=(9, 3.9))
    for mode, label in MODES:
        r = by_mode[mode]
        ys = [100 * r[f"recall@{k}"] for k in ks]
        col, ls, lw = look[mode]
        ax.plot(ks, ys, color=col, ls=ls, lw=lw, marker="o", ms=4.5, zorder=3)
        ly = label_y[mode] if label_y[mode] is not None else ys[-1]
        ax.text(6.25, ly, f"{ys[-1]:.0f}%  {label}", va="center", color=col if mode != "lexical" else t["text2"],
                fontsize=9.5, fontweight="bold" if mode in ("vector", "hybrid") else "normal")
    first = 100 * by_mode["hybrid"]["recall@1"]
    ax.annotate(f"Top 1 and top 3: the three modes\nthat use vectors tie at {first:.0f}% and "
                f"{100 * by_mode['hybrid']['recall@3']:.0f}%", (1.25, 99), color=t["text2"], fontsize=9, va="top")
    ax.set_xticks(ks, ["Top 1", "Top 3", "Top 6\n(what the model sees)"])
    ax.set_xlim(0.8, 6.15)
    ax.set_ylim(35, 102)
    ax.set_ylabel("Questions with the gold passage (%)")
    ax.yaxis.grid(True, color=t["grid"], lw=0.8)
    ax.set_axisbelow(True)
    n = by_mode["hybrid"]["n"]
    ax.set_title("The knowledge graph didn't earn its place")
    subtitle(ax, f"Share of {n} held-out answerable questions whose gold passage is in the top k, by search mode "
                 f"(one run)", t)
    save(fig, "retrieval", theme)


# outcome -> (short label on the bar, colour key, text colour key)
OUTCOMES = [
    ("correct", "correct", "ours", "on_ours"),
    ("refused", "refused, rightly", "ours", "on_ours"),
    ("false refusal", "refused", "base", "on_base"),
    ("wrong", "wrong", "ref", "on_ref"),
    ("answered (should refuse)", "answered", "ref", "on_ref"),
]
BAD = ("wrong", "answered (should refuse)")


def stacked(ax, rows, t, show_pct):
    """rows: list of (label, Counter of outcomes); one horizontal bar per row, top to bottom."""
    for i, (label, c) in enumerate(rows):
        n = sum(c.values())
        left = 0
        for key, _, col, on in OUTCOMES:
            v = c.get(key, 0)
            if not v:
                continue
            w = 100 * v / n
            ax.barh(i, w, left=left, height=0.62, color=t[col], edgecolor=t["surface"], lw=1.5)
            short = next(o[1] for o in OUTCOMES if o[0] == key)
            if show_pct:
                txt = f"{v} {short}\n({w:.0f}%)"
            elif key in BAD and w >= 12:
                txt = f"{v} {short}"
            else:
                txt = f"{v}"
            ax.text(left + w / 2, i, txt, ha="center", va="center", color=t[on], fontsize=9,
                    fontweight="bold" if key in BAD else "normal")
            left += w
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.tick_params(left=False)
    ax.spines["left"].set_visible(False)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter())


def legend(ax, t, y):
    items = [("ours", "Right: correct answer, or rightly refused"), ("base", "Refused, but the answer was there"),
             ("ref", "Wrong answer, or answered when it should refuse")]
    handles = [plt.Rectangle((0, 0), 1, 1, color=t[c], label=label) for c, label in items]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.45, y), ncol=2, frameon=False,
              labelcolor=t["text"], fontsize=9, handlelength=1.2, columnspacing=1.4)


def outcomes(d, t, theme):
    rows = [r for r in d["answer_rows"] if r["mode"] == "hybrid"]
    ans = Counter(r["outcome"] for r in rows if not r["abstain"])
    ref = Counter(r["outcome"] for r in rows if r["abstain"])
    fig, ax = plt.subplots(figsize=(9, 2.9))
    stacked(ax, [(f"Answer is in the\ndocuments ({sum(ans.values())})", ans),
                 (f"Must refuse\n({sum(ref.values())})", ref)], t, show_pct=True)
    runs = d.get("runs", 1)
    wrong = ans.get("wrong", 0) / max(1, sum(ans.values()))
    ax.set_title(f"About 1 answer in {round(1 / wrong) if wrong else '-'} is wrong, and it still comes with real quotes")
    subtitle(ax, f"Outcome per question, {len(rows) // runs} held-out questions, full workflow "
                 f"({'one run' if runs == 1 else f'{runs} runs pooled'}); "
                 f"orange = the user is told something false", t)
    save(fig, "outcomes", theme)


KIND_LABEL = {"number": "Number", "eligibility": "Eligibility", "deadline": "Deadline", "procedure": "Procedure",
              "definition": "Definition", "multi-doc": "Across documents", "other": "Other",
              "not-in-docs": "Not in the documents", "other-country": "Another country",
              "out-of-scope": "Out of scope"}


def kinds(d, t, theme):
    rows = [r for r in d["answer_rows"] if r["mode"] == "hybrid"]
    order = ["number", "eligibility", "procedure", "deadline", "multi-doc", "definition", "other",
             "not-in-docs", "other-country", "out-of-scope"]
    present = [k for k in order if any(r["kind"] == k for r in rows)]
    present += sorted({r["kind"] for r in rows} - set(present))
    data = [(f"{KIND_LABEL.get(k, k)} ({sum(r['kind'] == k for r in rows)})",
             Counter(r["outcome"] for r in rows if r["kind"] == k)) for k in present]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    stacked(ax, data, t, show_pct=False)
    split = sum(1 for k in present if not any(r["kind"] == k and r["abstain"] for r in rows)) - 0.5
    ax.axhline(split, color=t["muted"], lw=0.8, ls=(0, (3, 3)))
    ax.text(101, split - 0.1, "answerable", color=t["text2"], fontsize=8.5, va="bottom")
    ax.text(101, split + 0.1, "must refuse", color=t["text2"], fontsize=8.5, va="top")
    legend(ax, t, -0.09)
    ax.set_title("Wrong answers cluster in eligibility questions and gaps in the documents")
    runs = d.get("runs", 1)
    subtitle(ax, "Outcome per question kind, full workflow; bar = share of that kind, number = "
                 + ("questions" if runs == 1 else f"answers over {runs} runs"), t)
    save(fig, "kinds", theme)


if __name__ == "__main__":
    if not sys.argv[1:] and not RESULTS.exists():
        raise SystemExit(f"{RESULTS} is missing: run `python scripts/eval.py` first (uses API quota)")
    files = [Path(a) for a in sys.argv[1:]] or [RESULTS]
    runs = [json.loads(f.read_text()) for f in files]
    d = runs[0]
    d["answer_rows"] = [r for x in runs for r in x["answer_rows"]]  # retrieval is deterministic: taken from the first run
    d["runs"] = len(runs)
    for theme, t in THEMES.items():
        style(t)
        for fn in (retrieval, outcomes, kinds):
            fn(d, t, theme)
    print("\n".join(sorted(p.name for p in IMG.glob("readme-*.png"))))
