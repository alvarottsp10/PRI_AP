"""Generate the report figures (vector PDF) from the final collection.

Input:  data/processed/games_linked.jsonl (falls back to games_clean.jsonl)
        data/processed/collection_stats.json (from characterize.py)
Output: report/figures/*.pdf
"""

import json
import os
from collections import Counter, defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MaxNLocator

from common import COLLECTION_STATS, FIGURES_DIR, LINKED, STEAM_CLEAN, read_jsonl


SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]
OTHER = "#a3a29c"
INK = "#0b0b0b"
INK_MUTED = "#52514e"
GRID = "#e4e3df"
COLUMN_WIDTH = 3.33  # inches, ACM sigconf column
THIRD_WIDTH = 2.3    # inches, one of three figures side by side across the page

plt.rcParams.update({
    "font.size": 7.5,
    "axes.titlesize": 8,
    "axes.labelsize": 7.5,
    "axes.edgecolor": INK_MUTED,
    "axes.labelcolor": INK,
    "axes.linewidth": 0.6,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID,
    "grid.linewidth": 0.5,
    "xtick.color": INK_MUTED,
    "ytick.color": INK_MUTED,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "legend.frameon": False,
    "pdf.fonttype": 42,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
})

thousands = FuncFormatter(lambda value, _: f"{value:,.0f}")


def save(fig, name):
    fig.savefig(os.path.join(FIGURES_DIR, f"{name}.pdf"))
    plt.close(fig)
    print(f"  {name}.pdf")


def releases_by_year(games):
    years = Counter(g["release_year"] for g in games if g.get("release_year"))
    years = {y: c for y, c in years.items() if y >= 2006}
    fig, ax = plt.subplots(figsize=(THIRD_WIDTH, 1.75))
    ax.bar(list(years), list(years.values()), color=SERIES[0], width=0.75)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=5))
    ax.yaxis.set_major_formatter(thousands)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Games")
    save(fig, "releases_by_year")


def genre_share_by_year(games, top_genres):
    """Share of releases per year carrying each of the top-3 genres."""
    tracked = top_genres[:3]
    per_year = defaultdict(Counter)
    totals = Counter()
    for game in games:
        year = game.get("release_year")
        if not year or year < 2010:
            continue
        totals[year] += 1
        for genre in set(game.get("genres") or []):
            if genre in tracked:
                per_year[year][genre] += 1
    years = sorted(y for y in totals if totals[y] >= 50)

    fig, ax = plt.subplots(figsize=(THIRD_WIDTH, 1.75))
    for color, genre in zip(SERIES, tracked):
        share = [100 * per_year[y][genre] / totals[y] for y in years]
        ax.plot(years, share, color=color, linewidth=1.6, marker="o", markersize=2.5)
        ax.annotate(genre, (years[-1], share[-1]), xytext=(4, 0), textcoords="offset points",
                    va="center", color=INK, fontsize=7)
    step = 4
    ax.set_xticks(list(range(years[-1], years[0] - 1, -step))[::-1])
    ax.set_ylim(0, 100)
    ax.set_ylabel("Games with genre (%)")
    ax.set_xlim(years[0] - 0.5, years[-1] + 2.8)
    save(fig, "genre_share_by_year")


def wikipedia_coverage_by_reviews(games):
    buckets = [(0, 0, "0"), (1, 9, "1-9"), (10, 99, "10-99"), (100, 999, "100-999"),
               (1000, 9999, "1k-10k"), (10000, None, "10k+")]
    counts = Counter()
    linked = Counter()
    for game in games:
        reviews = game.get("total_reviews") or 0
        for low, high, label in buckets:
            if reviews >= low and (high is None or reviews <= high):
                counts[label] += 1
                if game.get("wikipedia"):
                    linked[label] += 1
                break
    labels = [label for _, _, label in buckets if counts[label]]
    share = [100 * linked[label] / counts[label] for label in labels]

    fig, ax = plt.subplots(figsize=(THIRD_WIDTH, 1.75))
    bars = ax.bar(labels, share, color=SERIES[0], width=0.65)
    for bar, value, label in zip(bars, share, labels):
        ax.annotate(f"{value:.1f}%", (bar.get_x() + bar.get_width() / 2, value),
                    xytext=(0, 2), textcoords="offset points", ha="center", va="bottom",
                    fontsize=6, color=INK_MUTED)
    ax.set_ylim(0, max(share + [1]) * 1.18)
    ax.grid(axis="x", visible=False)
    ax.set_xticks(range(len(labels)), [f"{label}\n{counts[label]:,}" for label in labels])
    ax.tick_params(axis="x", labelsize=5.5)
    ax.set_xlabel("User reviews (bucket, games)")
    ax.set_ylabel("Linked to Wikipedia (%)")
    save(fig, "wikipedia_coverage_by_reviews")


def text_lengths(games):
    steam = [g["description_words"] for g in games]
    wiki = [g["wikipedia_words"] for g in games if g["wikipedia"]]
    panels = [("Steam description", steam)] + ([("Wikipedia article", wiki)] if wiki else [])

    fig, axes = plt.subplots(1, len(panels), figsize=(COLUMN_WIDTH, 1.6), squeeze=False)
    for ax, (title, values) in zip(axes[0], panels):
        cap = sorted(values)[int(0.99 * (len(values) - 1))]
        ax.hist([min(v, cap) for v in values], bins=40, color=SERIES[0])
        ax.set_title(title, color=INK)
        ax.set_xlabel("Words (capped at p99)")
        ax.yaxis.set_major_formatter(thousands)
        ax.grid(axis="x", visible=False)
    axes[0][0].set_ylabel("Documents")
    fig.tight_layout(w_pad=1.0)
    save(fig, "text_lengths")


def description_length_by_genre(games, top_genres):
    by_genre = defaultdict(list)
    for game in games:
        for genre in set(game.get("genres") or []):
            if genre in top_genres:
                by_genre[genre].append(game["description_words"])
    order = sorted(top_genres, key=lambda g: sorted(by_genre[g])[len(by_genre[g]) // 2] if by_genre[g] else 0)

    fig, ax = plt.subplots(figsize=(COLUMN_WIDTH, 2.0))
    ax.boxplot([by_genre[g] for g in order], orientation="horizontal", showfliers=False, widths=0.55,
               patch_artist=True,
               boxprops={"facecolor": "#d6e6f8", "edgecolor": SERIES[0], "linewidth": 0.8},
               medianprops={"color": SERIES[0], "linewidth": 1.4},
               whiskerprops={"color": INK_MUTED, "linewidth": 0.6},
               capprops={"color": INK_MUTED, "linewidth": 0.6})
    ax.set_yticks(range(1, len(order) + 1), [f"{g} (n={len(by_genre[g]):,})" for g in order])
    ax.set_xlabel("Description length (words, outliers hidden)")
    ax.grid(axis="y", visible=False)
    save(fig, "description_length_by_genre")


def zipf(stats):
    freqs = stats["term_frequencies"]
    ranks = range(1, len(freqs) + 1)
    fig, ax = plt.subplots(figsize=(COLUMN_WIDTH * 0.55, 1.7))
    ax.loglog(ranks, freqs, color=SERIES[0], linewidth=1.4)
    ax.set_xlabel("Term rank")
    ax.set_ylabel("Frequency")
    save(fig, "zipf")


def top_terms(stats):
    terms = stats["top_terms_description"][:15][::-1]
    fig, ax = plt.subplots(figsize=(COLUMN_WIDTH * 0.45, 2.0))
    ax.barh([t for t, _ in terms], [c for _, c in terms], color=SERIES[0], height=0.65)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v / 1000:.0f}k"))
    ax.set_xlabel("Occurrences")
    ax.grid(axis="y", visible=False)
    save(fig, "top_terms")


def top_genres_tags(stats):
    genres = list(stats["genres"].items())[:10][::-1]
    tags = list(stats["top_tags"].items())[:10][::-1]
    fig, axes = plt.subplots(1, 2, figsize=(COLUMN_WIDTH * 2, 1.9))
    for ax, data, title in ((axes[0], genres, "Steam genres"), (axes[1], tags, "User tags")):
        ax.barh([k for k, _ in data], [v for _, v in data], color=SERIES[0], height=0.65)
        ax.set_title(title, color=INK)
        ax.xaxis.set_major_formatter(thousands)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Games")
    fig.tight_layout(w_pad=2.0)
    save(fig, "top_genres_tags")


def main():
    os.makedirs(FIGURES_DIR, exist_ok=True)
    source = LINKED if os.path.exists(LINKED) else STEAM_CLEAN
    # Keep only the fields the figures need (the full collection is large).
    games = []
    for game in read_jsonl(source):
        page = game.get("wikipedia")
        games.append({
            "genres": game.get("genres") or [],
            "release_year": game.get("release_year"),
            "total_reviews": game.get("total_reviews") or 0,
            "description_words": len(game["description"].split()),
            "wikipedia": bool(page),
            "wikipedia_words": sum(len((page.get(f) or "").split()) for f in
                                   ("lead", "gameplay", "plot", "development", "reception", "other"))
                               if page else 0,
        })
    with open(COLLECTION_STATS, encoding="utf-8") as file:
        stats = json.load(file)
    # Content genres chosen by characterize.py (business models excluded).
    top_genres = list(stats["genre_keywords"]) or list(stats["genres"])[:8]

    print(f"Generating figures from {len(games):,} documents")
    releases_by_year(games)
    genre_share_by_year(games, top_genres)
    wikipedia_coverage_by_reviews(games)
    text_lengths(games)
    description_length_by_genre(games, top_genres)
    zipf(stats)
    top_terms(stats)
    top_genres_tags(stats)
    print(f"Figures saved in {FIGURES_DIR}/")


if __name__ == "__main__":
    main()
