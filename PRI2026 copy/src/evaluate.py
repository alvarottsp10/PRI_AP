"""Evaluate the retrieval setups with the manual relevance judgments.

Inputs:  evaluation/judgments.csv  (filled by hand: relevant = 1 or 0)
         evaluation/runs/*.txt     (TREC runs from solr_query.py)
Outputs: evaluation/qrels.txt              (TREC qrels, also usable with trec_eval)
         evaluation/metrics.csv            (P@5, P@10 and AP per need and setup)
         report/tables/evaluation.tex      (table for the report)
         report/eval_stats.tex             (MAP values as LaTeX macros)
         report/figures/pr_curve.pdf       (mean 11-point precision-recall curve)
         evaluation/pr_curves_per_need.pdf (one curve per information need)

Only the top 10 results of each setup were judged (pooling). Results outside
the pool are treated as not relevant, and R, the number of relevant games of a
need, is the number of relevant games found in its pool. AP is AP@10 divided
by min(R, 10) (see average_precision).
"""

import csv
import glob
import json
import os
import sys
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


NEEDS = "evaluation/information_needs.json"
JUDGMENTS = "evaluation/judgments.csv"
QRELS = "evaluation/qrels.txt"
METRICS = "evaluation/metrics.csv"
TABLE = "report/tables/evaluation.tex"
MACROS = "report/eval_stats.tex"
PR_FIGURE = "report/figures/pr_curve.pdf"
PR_PER_NEED = "evaluation/pr_curves_per_need.pdf"
RECALL_LEVELS = [i / 10 for i in range(11)]
COLORS = {"simple": "#a3a29c", "boosted": "#2a78d6"}



def detect_delimiter(file):
    """Excel (PT) saves with ";", Numbers and Google Sheets with ","."""
    header = file.readline()
    file.seek(0)
    return ";" if header.count(";") > header.count(",") else ","

def read_judgments():
    qrels = defaultdict(set)
    missing = 0
    with open(JUDGMENTS, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter=detect_delimiter(file)):
            value = row["relevant"].strip()
            if value not in ("0", "1"):
                missing += 1
                continue
            relevant = qrels[row["need"]]  # creates the entry even with no relevant game
            if value == "1":
                relevant.add(row["appid"])
    if missing:
        sys.exit(f"{missing} rows of {JUDGMENTS} have no judgment (use 1 or 0).")
    return qrels


def read_runs():
    runs = {}
    for path in sorted(glob.glob("evaluation/runs/*.txt")):
        name = os.path.splitext(os.path.basename(path))[0]
        ranking = defaultdict(list)
        with open(path, encoding="utf-8") as file:
            for line in file:
                need, _, appid, rank, _, _ = line.split()
                ranking[need].append((int(rank), appid))
        runs[name] = {need: [appid for _, appid in sorted(items)]
                      for need, items in ranking.items()}
    # baseline first, then the other setups
    return dict(sorted(runs.items(), key=lambda item: (item[0] != "simple", item[0])))


def precision_at(ranking, relevant, k):
    return sum(1 for appid in ranking[:k] if appid in relevant) / k


def average_precision(ranking, relevant, depth=10):
    """AP@depth: precision at each relevant rank of the top `depth`, averaged over
    min(R, depth), the number of relevant games the top `depth` could hold.
    So AP@10 = 1 exactly when every result that could be relevant is relevant
    and they come first; with R >= 10, P@10 = 1 implies AP@10 = 1."""
    if not relevant:
        return 0.0
    hits, total = 0, 0.0
    for rank, appid in enumerate(ranking[:depth], 1):
        if appid in relevant:
            hits += 1
            total += hits / rank
    return total / min(len(relevant), depth)


def interpolated_pr(ranking, relevant):
    """11-point interpolated precision (standard TREC definition)."""
    points, hits = [], 0
    for rank, appid in enumerate(ranking, 1):
        if appid in relevant:
            hits += 1
        points.append((hits / len(relevant), hits / rank))
    return [max([p for r, p in points if r >= level], default=0.0)
            for level in RECALL_LEVELS]


def plot_curve(ax, curves, title=None):
    for name, values in curves.items():
        ax.plot(RECALL_LEVELS, values, marker="o", markersize=2.5, linewidth=1.2,
                color=COLORS.get(name), label=name)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.05)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    if title:
        ax.set_title(title)
    ax.grid(color="#e4e3df", linewidth=0.5)
    ax.spines[["top", "right"]].set_visible(False)


def main():
    plt.rcParams.update({"font.size": 7.5, "legend.frameon": False,
                         "pdf.fonttype": 42, "savefig.bbox": "tight"})
    qrels = read_judgments()
    runs = read_runs()
    with open(NEEDS, encoding="utf-8") as file:
        needs = [need["id"] for need in json.load(file)]

    with open(QRELS, "w", encoding="utf-8") as file:
        for need in needs:
            for appid in sorted(qrels[need]):
                file.write(f"{need} 0 {appid} 1\n")

    metrics = {name: {} for name in runs}
    curves = {name: {} for name in runs}
    for name, ranking in runs.items():
        for need in needs:
            relevant = qrels[need]
            docs = ranking.get(need, [])
            metrics[name][need] = {
                "P@5": precision_at(docs, relevant, 5),
                "P@10": precision_at(docs, relevant, 10),
                "AP": average_precision(docs, relevant),
                "relevant": len(relevant),
            }
            if relevant:
                curves[name][need] = interpolated_pr(docs, relevant)

    with open(METRICS, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["setup", "need", "relevant_in_pool", "P@5", "P@10", "AP"])
        for name in runs:
            for need in needs:
                m = metrics[name][need]
                writer.writerow([name, need, m["relevant"], f"{m['P@5']:.2f}",
                                 f"{m['P@10']:.2f}", f"{m['AP']:.3f}"])

    names = list(runs)
    mean = {name: {key: sum(metrics[name][n][key] for n in needs) / len(needs)
                   for key in ("P@10", "AP")} for name in names}

    print(f"{'need':6}" + "".join(f"{name + ' P@10':>15}{name + ' AP':>13}" for name in names))
    for need in needs:
        print(f"{need:6}" + "".join(f"{metrics[n][need]['P@10']:15.2f}{metrics[n][need]['AP']:13.3f}"
                                    for n in names))
    print(f"{'mean':6}" + "".join(f"{mean[n]['P@10']:15.2f}{mean[n]['AP']:13.3f}" for n in names))
    print("(mean AP = MAP)")

    os.makedirs(os.path.dirname(TABLE), exist_ok=True)
    with open(TABLE, "w", encoding="utf-8") as file:
        file.write("% Generated by src/evaluate.py -- do not edit by hand.\n")
        file.write("\\begin{tabular}{l" + "rr" * len(names) + "}\n\\toprule\n")
        file.write(" & " + " & ".join(f"\\multicolumn{{2}}{{c}}{{{n}}}" for n in names) + " \\\\\n")
        file.write("Need & " + " & ".join("P@10 & AP" for _ in names) + " \\\\\n\\midrule\n")
        for need in needs:
            file.write(need + " & " + " & ".join(
                f"{metrics[n][need]['P@10']:.2f} & {metrics[n][need]['AP']:.2f}" for n in names) + " \\\\\n")
        file.write("\\midrule\nMean & " + " & ".join(
            f"{mean[n]['P@10']:.2f} & {mean[n]['AP']:.2f}" for n in names) + " \\\\\n")
        file.write("\\bottomrule\n\\end{tabular}\n")

    with open(MACROS, "w", encoding="utf-8") as file:
        file.write("% Generated by src/evaluate.py -- do not edit by hand.\n")
        for name in names:
            label = name.capitalize()
            file.write(f"\\newcommand{{\\map{label}}}{{{mean[name]['AP']:.2f}}}\n")
            file.write(f"\\newcommand{{\\pten{label}}}{{{mean[name]['P@10']:.2f}}}\n")

    mean_curves = {}
    for name in names:
        valid = list(curves[name].values())
        mean_curves[name] = [sum(c[i] for c in valid) / len(valid) for i in range(11)] if valid else [0] * 11
    fig, ax = plt.subplots(figsize=(3.33, 1.9))
    plot_curve(ax, mean_curves)
    ax.legend(loc="upper right")
    os.makedirs(os.path.dirname(PR_FIGURE), exist_ok=True)
    fig.savefig(PR_FIGURE)
    plt.close(fig)

    fig, axes = plt.subplots(1, len(needs), figsize=(2.2 * len(needs), 2.0), sharey=True)
    for ax, need in zip(axes if len(needs) > 1 else [axes], needs):
        plot_curve(ax, {name: curves[name].get(need, [0] * 11) for name in names}, need)
    axes[0].legend(loc="lower left") if len(needs) > 1 else None
    fig.savefig(PR_PER_NEED)
    plt.close(fig)

    print(f"Saved {QRELS}, {METRICS}, {TABLE}, {MACROS}, {PR_FIGURE}, {PR_PER_NEED}")


if __name__ == "__main__":
    main()