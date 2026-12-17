"""Pool, evaluate and check the relevance judgments of the final evaluation.

  python src/evaluate_m3.py pool        # blinded pool -> evaluation/m3/judgments.csv
  python src/evaluate_m3.py evaluate    # metrics, curves and report tables
  python src/evaluate_m3.py sample      # blind sample for the human agreement check
  python src/evaluate_m3.py agreement   # Cohen's kappa between the judges

Main runs are pooled to depth 20 and ablation runs to depth 10. Judgments
already made (M2 pool, earlier M3 pool) are carried over by (need, appid).
AP@10 sums the precision at each relevant position of the top ten and divides
it by min(R, 10), where R is the number of relevant games known for the need
(from the whole pool). With R >= 10, P@10 = 1 implies AP@10 = 1. Recall@10 and
the precision-recall curves use R itself.
"""

import argparse
import csv
import hashlib
import json
import random
from pathlib import Path

import numpy as np

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from build_pool import FIELDS, NEEDS, OUTPUT as M2_JUDGMENTS, detect_delimiter
from common import LINKED, read_jsonl
from evaluate import RECALL_LEVELS, average_precision, interpolated_pr, precision_at
from search_m3 import (ABLATION_RUNS, DEPTH, LEXICAL_ABLATIONS, MAIN_RUNS, ROOT,
                       RUNS, run_depth)

TABLES = Path("report/tables")
FIGURES = Path("report/figures")
MACROS = Path("report/m3_stats.tex")
EARLIER = Path("evaluation/m3/judgments_previous.csv")
SAMPLE = ROOT / "agreement_sample.csv"
AGREEMENT_TEX = Path("report/m3_agreement.tex")
LABELS = {
    "simple": "Simple", "boosted": "Boosted", "dense": "Dense", "passages": "Passages",
    "hybrid": "Hybrid", "english_basic": "English analysis only",
    "simple_fields": "Boosted fields, simple analysis", "boosted_nopf": "Boosted without pf",
    "boosted_noname": "Boosted, name weight 1", "hybrid_dense": "Fusion with dense",
    "hybrid_boosted": "Fusion with boosted", "tuned": "Tuned hybrid",
}
# The final system (simple + dense fusion) is pooled to depth 20 and reported next to the main runs.
REPORTED = MAIN_RUNS + ("hybrid_dense",)
REPORT_LABELS = {**LABELS, "hybrid_dense": "Final (simple+dense)"}
COLORS = {"simple": "#a3a29c", "boosted": "#2a78d6", "dense": "#e3a33b",
          "passages": "#c2513f", "hybrid": "#2a9d6f", "tuned": "#1b2540",
          "hybrid_dense": "#8e44ad"}
METRICS = ("P@5", "P@10", "AP@10", "nDCG@10", "Recall@10")


def load_runs(root):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest["needs_sha256"] != hashlib.sha256(Path(NEEDS).read_bytes()).hexdigest():
        raise ValueError("Information needs changed since retrieval. Regenerate the runs.")
    needs = json.loads(Path(NEEDS).read_text(encoding="utf-8"))
    runs = {name: json.loads((root / "runs" / f"{name}.json").read_text(encoding="utf-8"))
            for name in RUNS}
    pool = {need["id"]: {} for need in needs}
    for name, run in runs.items():
        for need in needs:
            docs = run[need["id"]]["results"][:run_depth(name)]
            pool[need["id"]].update({doc["id"]: doc["name"] for doc in docs})
    return needs, runs, pool, manifest


def read_labels(path, column="relevant"):
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {(row["need"], row["appid"]): (row.get(column) or "").strip()
                for row in csv.DictReader(file, delimiter=detect_delimiter(file))}


def write_csv(path, fields, rows, delimiter=",", encoding="utf-8"):
    with path.open("w", newline="", encoding=encoding) as file:
        writer = csv.DictWriter(file, fieldnames=fields, delimiter=delimiter, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_pool(path, pool, source, manifest):
    with source.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != manifest["source_sha256"]:
            raise ValueError("The collection differs from the semantic index. Rebuild the index.")
    labels = {}
    for earlier in (Path(M2_JUDGMENTS), EARLIER, path):
        labels.update({key: label for key, label in read_labels(earlier).items()
                       if label in ("0", "1")})
    ids = set().union(*(names.keys() for names in pool.values()))
    details = {str(game["appid"]): game for game in read_jsonl(source)
               if str(game["appid"]) in ids}
    rows, rng = [], random.Random(42)
    for qid, names in pool.items():
        appids = sorted(names)
        rng.shuffle(appids)
        for appid in appids:
            game = details[appid]
            rows.append({
                "need": qid, "appid": appid, "name": names[appid],
                "steam_url": f"https://store.steampowered.com/app/{appid}",
                "genres": ", ".join(game.get("genres") or []),
                "tags": ", ".join(list(game.get("tags") or {})[:10]),
                "linux": game.get("linux"), "positive_ratio": game.get("positive_ratio"),
                "short_description": game.get("short_description") or game.get("description"),
                "total_reviews": game.get("total_reviews"),
                "relevant": labels.get((qid, appid), ""),
            })
    write_csv(path, [*FIELDS[:-1], "total_reviews", "relevant"], rows,
              delimiter=";", encoding="utf-8-sig")
    pending = sum(row["relevant"] not in ("0", "1") for row in rows)
    print(f"Saved {path}: {len(rows)} pairs, {len(rows) - pending} carried over, {pending} to judge")


def ndcg(flags, positives):
    discounts = 1 / np.log2(np.arange(2, DEPTH + 2))
    ideal = discounts[:min(positives, DEPTH)].sum()
    return float(np.dot(flags, discounts[:len(flags)]) / ideal) if ideal else 0.0


def evaluate(root, needs, runs, pool, labels):
    missing = [(qid, appid) for qid, ids in pool.items() for appid in ids
               if labels.get((qid, appid)) not in ("0", "1")]
    if missing:
        raise ValueError(f"{len(missing)} pooled games still need a 0/1 judgment")
    relevant = {qid: {appid for appid in ids if labels[qid, appid] == "1"}
                for qid, ids in pool.items()}
    (root / "qrels.txt").write_text(
        "".join(f"{qid} 0 {appid} {labels[qid, appid]}\n"
                for qid, ids in pool.items() for appid in sorted(ids)), encoding="utf-8")

    rows, curves = [], {qid: {} for qid in pool}
    for name, run in runs.items():
        per_need = []
        for qid, positives in relevant.items():
            full = [doc["id"] for doc in run[qid]["results"]]
            top = full[:DEPTH]
            flags = [appid in positives for appid in top]
            per_need.append({
                "setup": name, "need": qid, "relevant_in_pool": len(positives),
                "P@5": precision_at(top, positives, 5),
                "P@10": precision_at(top, positives, DEPTH),
                "AP@10": average_precision(top, positives),
                "nDCG@10": ndcg(flags, len(positives)),
                "Recall@10": sum(flags) / len(positives) if positives else 0.0,
                "judgments_by_rank": "".join("R" if flag else "N" for flag in flags),
            })
            if name in REPORTED:
                curves[qid][name] = interpolated_pr(full, positives)
        rows.extend(per_need)
        rows.append({"setup": name, "need": "mean",
                     **{metric: float(np.mean([row[metric] for row in per_need]))
                        for metric in METRICS}})
    write_csv(root / "metrics.csv",
              ["setup", "need", "relevant_in_pool", *METRICS, "judgments_by_rank"], rows)

    top_rows = [{"setup": name, "need": need["id"], "rank": doc["rank"], "appid": doc["id"],
                 "name": doc["name"], "score": doc["score"],
                 "relevant": labels[need["id"], doc["id"]]}
                for name in REPORTED for need in needs
                for doc in runs[name][need["id"]]["results"][:5]]
    write_csv(root / "top_results.csv",
              ["setup", "need", "rank", "appid", "name", "score", "relevant"], top_rows)

    mean = {row["setup"]: row for row in rows if row["need"] == "mean"}
    need_rows = {(row["setup"], row["need"]): row for row in rows if row["need"] != "mean"}
    write_tables(needs, runs, labels, relevant, mean, need_rows, pool)
    plot_curves(needs, curves)

    print(f"{'Run':16}" + "".join(f"{metric:>10}" for metric in METRICS))
    for name in RUNS:
        print(f"{name:16}" + "".join(f"{mean[name][metric]:10.3f}" for metric in METRICS))


def tex(text):
    for old, new in (("\\", ""), ("&", "\\&"), ("%", "\\%"), ("#", "\\#"), ("_", "\\_"),
                     ("$", "\\$"), ("{", ""), ("}", ""), ("~", "-"), ("^", "")):
        text = text.replace(old, new)
    return text


def short(name, limit=30):
    return name if len(name) <= limit else name[:limit - 1].rstrip() + "…"


def write_tables(needs, runs, labels, relevant, mean, need_rows, pool):
    TABLES.mkdir(parents=True, exist_ok=True)
    head = "Run & P@5 & P@10 & MAP@10 & nDCG@10 \\\\"
    lines = ["\\begin{tabular}{@{}lrrrr@{}}", "\\toprule", head, "\\midrule"]
    best = {metric: max(mean[name][metric] for name in REPORTED) for metric in METRICS}
    for name in REPORTED:
        cells = []
        for metric in ("P@5", "P@10", "AP@10", "nDCG@10"):
            value = f"{mean[name][metric]:.3f}"
            cells.append(f"\\textbf{{{value}}}" if np.isclose(mean[name][metric], best[metric]) else value)
        lines.append(f"{REPORT_LABELS[name]} & " + " & ".join(cells) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (TABLES / "m3_main.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    lines = ["\\begin{tabular}{@{}llrrl@{}}", "\\toprule",
             "Need & Run & P@10 & AP@10 & Top ten \\\\", "\\midrule"]
    for need in needs:
        qid = need["id"]
        for index, name in enumerate(REPORTED):
            row = need_rows[name, qid]
            label = f"{qid} ($R={row['relevant_in_pool']}$)" if index == 0 else ""
            lines.append(f"{label} & {REPORT_LABELS[name]} & {row['P@10']:.1f} & {row['AP@10']:.3f} & "
                         f"\\texttt{{{row['judgments_by_rank']}}} \\\\")
        lines.append("\\midrule" if need is not needs[-1] else "\\bottomrule")
    lines.append("\\end{tabular}")
    (TABLES / "m3_per_need.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    comparisons = [
        ("english_basic", "simple", "English analysis, same fields"),
        ("simple_fields", "simple", "Boosted fields, simple analysis"),
        ("boosted_nopf", "boosted", "Boosted without phrase boost"),
        ("boosted_noname", "boosted", "Boosted with name weight 1"),
        ("hybrid_dense", "hybrid", "Fusion with dense, not passages"),
        ("hybrid_boosted", "hybrid", "Fusion with boosted, not simple"),
    ]
    lines = ["\\begin{tabular}{@{}llrrr@{}}", "\\toprule",
             "Change & vs & P@10 & MAP@10 & $\\Delta$MAP \\\\", "\\midrule"]
    for name, reference, label in comparisons:
        delta = mean[name]["AP@10"] - mean[reference]["AP@10"]
        lines.append(f"{label} & {LABELS[reference]} & {mean[name]['P@10']:.3f} & "
                     f"{mean[name]['AP@10']:.3f} & {delta:+.3f} \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (TABLES / "m3_ablation.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    columns = " & ".join(REPORT_LABELS[name] for name in REPORTED)
    lines = [f"\\begin{{tabular}}{{@{{}}l{'p{0.125\\textwidth}' * len(REPORTED)}@{{}}}}",
             "\\toprule", f"Need & {columns} \\\\", "\\midrule"]
    for need in needs:
        qid = need["id"]
        cells = []
        for name in REPORTED:
            entries = []
            for doc in runs[name][qid]["results"][:3]:
                mark = "R" if labels[qid, doc["id"]] == "1" else "N"
                entries.append(f"{doc['rank']}.~{tex(short(doc['name']))} ({mark})")
            cells.append("\\newline ".join(entries))
        lines.append(f"{qid} & " + " & ".join(cells) + " \\\\")
        lines.append("\\midrule" if need is not needs[-1] else "\\bottomrule")
    lines.append("\\end{tabular}")
    (TABLES / "m3_top.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    judged = sum(len(ids) for ids in pool.values())
    macros = {
        "mThreePairs": f"{judged:,}".replace(",", "{,}"),
        "mThreeRelevant": str(sum(len(ids) for ids in relevant.values())),
    }
    for name in RUNS:
        key = "".join(part.capitalize() for part in name.split("_"))
        macros[f"mtMap{key}"] = f"{mean[name]['AP@10']:.3f}"
        macros[f"mtPten{key}"] = f"{mean[name]['P@10']:.3f}"
        macros[f"mtPfive{key}"] = f"{mean[name]['P@5']:.3f}"
        macros[f"mtNdcg{key}"] = f"{mean[name]['nDCG@10']:.3f}"
    MACROS.write_text("% Generated by src/evaluate_m3.py -- do not edit by hand.\n" + "".join(
        f"\\newcommand{{\\{key}}}{{{value}}}\n" for key, value in macros.items()), encoding="utf-8")


def plot_curves(needs, curves):
    plt.rcParams.update({"font.size": 7.5, "legend.frameon": False,
                         "pdf.fonttype": 42, "savefig.bbox": "tight"})

    def draw(ax, data, title=None):
        for name in REPORTED:
            ax.plot(RECALL_LEVELS, data[name], marker="o", markersize=2.2,
                    color=COLORS[name], label=REPORT_LABELS[name],
                    linewidth=1.8 if name == "hybrid_dense" else 1.1)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1.05)
        ax.set_xlabel("Recall")
        if title:
            ax.set_title(title, fontsize=8)
        ax.grid(color="#e4e3df", linewidth=0.5)
        ax.spines[["top", "right"]].set_visible(False)

    mean = {name: np.mean([curves[need["id"]][name] for need in needs], axis=0)
            for name in REPORTED}
    fig, ax = plt.subplots(figsize=(3.3, 2.2))
    draw(ax, mean)
    ax.set_ylabel("Precision")
    ax.legend(fontsize=6, ncol=1, loc="upper right")
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / "m3_pr_curve.pdf")
    plt.close(fig)

    fig, axes = plt.subplots(1, len(needs), figsize=(7, 1.9), sharey=True)
    for ax, need in zip(axes, needs):
        draw(ax, curves[need["id"]], need["id"])
    axes[0].set_ylabel("Precision")
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, fontsize=6.5, ncol=len(names), loc="lower center",
               bbox_to_anchor=(0.5, -0.2))
    fig.savefig(FIGURES / "m3_pr_per_need.pdf")
    plt.close(fig)


def build_sample(path, judgments, size=40):
    """Blind stratified sample: half judged relevant, half not, across the needs."""
    rows = []
    with judgments.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file, delimiter=detect_delimiter(file)))
    rng = random.Random(7)
    picked = []
    for label in ("1", "0"):
        group = [row for row in rows if row["relevant"] == label]
        rng.shuffle(group)
        picked += group[:size // 2]
    rng.shuffle(picked)
    fields = ["need", "appid", "name", "steam_url", "short_description", "judge"]
    write_csv(path, fields, [{**row, "judge": ""} for row in picked],
              delimiter=";", encoding="utf-8-sig")
    print(f"Saved {path} ({len(picked)} pairs). Fill the judge column with 1/0.")


def kappa(first, second):
    pairs = [(a, b) for a, b in zip(first, second) if a in ("0", "1") and b in ("0", "1")]
    if not pairs:
        return None, 0
    observed = sum(a == b for a, b in pairs) / len(pairs)
    p_first = sum(a == "1" for a, _ in pairs) / len(pairs)
    p_second = sum(b == "1" for _, b in pairs) / len(pairs)
    expected = p_first * p_second + (1 - p_first) * (1 - p_second)
    return ((observed - expected) / (1 - expected) if expected < 1 else 1.0), len(pairs)


def agreement(path, judgments):
    """Cohen's kappa between the pool labels and an independent human judge."""
    labels = read_labels(judgments)
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file, delimiter=detect_delimiter(file)))
    pool = [labels[row["need"], row["appid"]] for row in rows]
    human = [row["judge"].strip() for row in rows]
    value, count = kappa(pool, human)
    observed = sum(a == b for a, b in zip(pool, human) if b in ("0", "1"))
    result = {"kappa": value, "pairs": count, "agreements": observed,
              "disagreements": [{"need": row["need"], "appid": row["appid"], "name": row["name"],
                                 "pool": label, "judge": row["judge"].strip()}
                                for row, label in zip(rows, pool)
                                if row["judge"].strip() in ("0", "1") and row["judge"].strip() != label]}
    print(f"pool vs judge: kappa = {value if value is None else round(value, 3)} "
          f"({observed}/{count} agreements)")
    (ROOT / "agreement.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    write_agreement_macros(result, len(rows))


def write_agreement_macros(result, size):
    value = result.get("kappa")
    AGREEMENT_TEX.write_text(
        "% Generated by src/evaluate_m3.py agreement -- do not edit by hand.\n"
        f"\\newcommand{{\\agreeSample}}{{{size}}}\n"
        f"\\newcommand{{\\agreeCount}}{{{result.get('agreements', 0)}}}\n"
        f"\\newcommand{{\\kappaPool}}{{{'--' if value is None else f'{value:.2f}'}}}\n",
        encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("pool", "evaluate", "sample", "agreement"))
    parser.add_argument("--directory", type=Path, default=ROOT)
    parser.add_argument("--input", type=Path, default=Path(LINKED))
    args = parser.parse_args()
    judgments = args.directory / "judgments.csv"
    try:
        if args.action == "sample":
            build_sample(SAMPLE, judgments)
            return
        if args.action == "agreement":
            agreement(SAMPLE, judgments)
            return
        needs, runs, pool, manifest = load_runs(args.directory)
        if args.action == "pool":
            build_pool(judgments, pool, args.input, manifest)
        else:
            evaluate(args.directory, needs, runs, pool, read_labels(judgments))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
