"""Build the M3 slides (HTML) from the evaluation results, then export them to PDF.

  .venv/bin/python report/slides/build.py

Reads evaluation/m3/metrics.csv and report/*.tex, fills template.html and writes
index.html; Google Chrome (headless) prints it to Milestones/milestone3/demo-76.pdf.
"""

import csv
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUTPUT = ROOT / "Milestones/milestone3/demo-76.pdf"

rows = list(csv.DictReader(open(ROOT / "evaluation/m3/metrics.csv")))
mean = {r["setup"]: r for r in rows if r["need"] == "mean"}
per = {(r["setup"], r["need"]): r for r in rows if r["need"] != "mean"}


def macros(path):
    values = {}
    for line in open(path, encoding="utf-8"):
        match = re.match(r"\\newcommand\{\\(\w+)\}\{(.*)\}\s*$", line)
        if match:
            values[match[1]] = match[2].replace("{,}", ",")
    return values


stats = macros(ROOT / "report/stats.tex")
m3 = macros(ROOT / "report/m3_stats.tex")
agree = macros(ROOT / "report/m3_agreement.tex")
m2 = macros(ROOT / "report/eval_stats.tex")
f3 = lambda value: f"{float(value):.3f}"

MAIN = [("simple", "Simple"), ("boosted", "Boosted"), ("dense", "Dense"),
        ("passages", "Passages"), ("hybrid", "Hybrid (passages)"), ("tuned", "Tuned hybrid"),
        ("hybrid_dense", "Final (simple + dense)")]
GRID_RUNS = [run for run in MAIN if run[0] != "tuned"]
METRICS = ("P@5", "P@10", "AP@10", "nDCG@10")


def strip(judgments):
    return "".join(f'<span class="sq {"g" if c == "R" else "r"}"></span>' for c in judgments)


best = {m: max(float(mean[k][m]) for k, _ in MAIN) for m in METRICS}
main_rows = "".join(
    f"<tr{' class=final' if k == 'hybrid_dense' else ''}><td>{label}</td>" + "".join(
        f'<td class="{"win" if abs(float(mean[k][m]) - best[m]) < 1e-9 else ""}">{f3(mean[k][m])}</td>'
        for m in METRICS) + "</tr>" for k, label in MAIN)

grid = "<tr><th></th>" + "".join(f"<th>{n}</th>" for n in ("IN1", "IN2", "IN3", "IN4")) + "</tr>"
for k, label in GRID_RUNS:
    grid += f"<tr><td class='rl'>{label}</td>" + "".join(
        f"<td>{strip(per[k, n]['judgments_by_rank'])}<div class='ap'>AP@10 {f3(per[k, n]['AP@10'])}</div></td>"
        for n in ("IN1", "IN2", "IN3", "IN4")) + "</tr>"

top = {}
for r in csv.DictReader(open(ROOT / "evaluation/m3/top_results.csv")):
    if int(r["rank"]) <= 3:
        top.setdefault((r["setup"], r["need"]), []).append(r)
top_rows = ""
for n in ("IN1", "IN2", "IN3", "IN4"):
    top_rows += f"<tr><td class='need'>{n}</td>"
    for k in ("simple", "boosted", "hybrid_dense"):
        cell = "<br>".join(
            f'<span class="badge {"R" if r["relevant"] == "1" else "N"}">{"R" if r["relevant"] == "1" else "N"}</span>'
            + (r["name"] if len(r["name"]) <= 30 else r["name"][:28].rstrip() + "…").replace("&", "&amp;")
            for r in top[k, n])
        top_rows += f"<td>{cell}</td>"
    top_rows += "</tr>"

ablations = [("english_basic", "simple", "English analysis, same fields as simple"),
             ("simple_fields", "simple", "Boosted fields on the simple analysis"),
             ("boosted_nopf", "boosted", "Boosted without phrase boost"),
             ("boosted_noname", "boosted", "Boosted with name weight 1 (not 3)"),
             ("hybrid_dense", "hybrid", "Fusion with dense instead of passages"),
             ("hybrid_boosted", "hybrid", "Fusion with boosted instead of simple")]
ablation_rows = ""
for k, ref, label in ablations:
    delta = float(mean[k]["AP@10"]) - float(mean[ref]["AP@10"])
    cls = "up" if delta > 0.02 else ("down" if delta < -0.02 else "eq")
    highlight = " class='hl'" if k in ("boosted_noname", "hybrid_dense") else ""
    ablation_rows += (f"<tr{highlight}><td>{label}</td><td>{f3(mean[ref]['AP@10'])}</td>"
                      f"<td>{f3(mean[k]['AP@10'])}</td><td class='{cls}'>{delta:+.3f}</td></tr>")

values = {
    "MAIN_ROWS": main_rows, "GRID": grid, "TOP": top_rows, "ABL": ablation_rows,
    "DOCS": stats["numDocuments"], "RAW": stats["numRawGames"], "WIKI": stats["numWikipedia"],
    "PCTWIKI": stats["pctWikipedia"], "PAIRS": m3["mThreePairs"],
    "KAPPA": agree["kappaPool"], "M2_MAP_SIMPLE": m2["mapSimple"], "M2_MAP_BOOSTED": m2["mapBoosted"], "AGREE": agree["agreeCount"], "SAMPLE": agree["agreeSample"],
}
for key, run, metric in (("MAP_SIMPLE", "simple", "AP@10"), ("MAP_BOOSTED", "boosted", "AP@10"),
                         ("MAP_DENSE", "dense", "AP@10"), ("MAP_PASS", "passages", "AP@10"),
                         ("MAP_HYBRID", "hybrid", "AP@10"), ("P5_HYBRID", "hybrid", "P@5"),
                         ("MAP_FINAL", "hybrid_dense", "AP@10"), ("P10_FINAL", "hybrid_dense", "P@10"),
                         ("P5_FINAL", "hybrid_dense", "P@5"), ("MAP_NONAME", "boosted_noname", "AP@10")):
    values[key] = f3(mean[run][metric])

html = (HERE / "template.html").read_text(encoding="utf-8")
for key, value in values.items():
    html = html.replace("{{" + key + "}}", value)
(HERE / "index.html").write_text(html, encoding="utf-8")
subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                f"--user-data-dir={HERE / '.chrome'}", "--virtual-time-budget=8000",
                f"--print-to-pdf={OUTPUT}", (HERE / "index.html").as_uri()],
               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(f"Saved {OUTPUT}")
