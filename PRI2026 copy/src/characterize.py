"""Characterize the final document collection.

Input:  data/processed/games_linked.jsonl (falls back to games_clean.jsonl)
        data/processed/processing_stats.json, link_stats.json (if present)
Output: data/processed/collection_stats.json
        report/stats.tex           (LaTeX macros with every number in the report)
        report/tables/*.tex        (tables included by the report)

Text analysis
  - vocabulary and term statistics over Steam descriptions and Wikipedia text
  - most frequent terms (English stop words removed)
  - distinctive terms per genre: weighted log-odds ratio with an informative
    Dirichlet prior (Monroe et al., 2008), on document frequencies, each game
    counted in every genre it has
  - named entities (spaCy en_core_web_sm) over fixed random samples of Steam
    descriptions and Wikipedia articles, with noise filtering
"""

import json
import os
import random
import re
import statistics
from collections import Counter, defaultdict

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

from common import (
    COLLECTION_STATS, LINK_STATS, LINKED, PROCESSING_STATS, REPORT_STATS_TEX,
    STEAM_CLEAN, read_jsonl,
)


NER_SAMPLE_SIZE = 1000          # per source (Steam, Wikipedia)
NER_SEED = 42
TOP_GENRES = 8
# Steam "genres" that describe a business model or a software type, not content.
NON_CONTENT_GENRES = {
    "Free To Play", "Early Access", "Utilities", "Design & Illustration",
    "Animation & Modeling", "Video Production", "Audio Production", "Education",
    "Software Training", "Web Publishing", "Photo Editing", "Game Development",
    "Accounting", "Movie", "Documentary", "Episodic", "Short", "Tutorial", "360 Video",
}
INVISIBLE_RE = re.compile(r"[\u2800\u200b-\u200f\u2060\ufeff\u00ad]")
WIKIPEDIA_FIELDS = ("lead", "gameplay", "plot", "development", "reception", "other")
TOKEN_RE = re.compile(r"[a-z][a-z'\-]*[a-z]|[a-z]")
TABLES_DIR = "report/tables"
WIKIDATA_FIELDS = ("genres", "game_modes", "platforms", "developers", "publishers",
                   "engines", "country_of_origin", "series", "narrative_locations",
                   "characters", "main_subjects")


def tokenize(text):
    return TOKEN_RE.findall(text.lower())


def content_terms(tokens):
    return [t for t in tokens if t not in ENGLISH_STOP_WORDS and len(t) > 2]


def describe(values):
    if not values:
        return {"count": 0, "mean": 0, "median": 0, "p90": 0, "min": 0, "max": 0}
    array = np.array(values)
    return {
        "count": int(array.size),
        "mean": float(array.mean()),
        "median": float(np.median(array)),
        "p90": float(np.percentile(array, 90)),
        "min": int(array.min()),
        "max": int(array.max()),
    }


def load_json(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    return {}


def distinctive_terms(df_by_genre, df_total, docs_by_genre, docs_total,
                       top_n=8, min_df=50, prior_scale=1000.0):
    """Weighted log-odds ratio with informative Dirichlet prior
    (Monroe, Colaresi and Quinn, 2008). Compares the document frequency of
    each term in a genre against all other games; returns the terms with the
    highest z-scores."""
    result = {}
    alpha0 = prior_scale
    for genre, counts in df_by_genre.items():
        n_g = docs_by_genre[genre]
        n_r = docs_total - n_g
        scores = {}
        for term, y_g in counts.items():
            if y_g < min_df:
                continue
            y_r = df_total[term] - y_g
            alpha = alpha0 * df_total[term] / docs_total
            delta = (np.log((y_g + alpha) / (n_g + alpha0 - y_g - alpha))
                     - np.log((y_r + alpha) / (n_r + alpha0 - y_r - alpha)))
            variance = 1 / (y_g + alpha) + 1 / (y_r + alpha)
            scores[term] = delta / np.sqrt(variance)
        result[genre] = [t for t, _ in sorted(scores.items(), key=lambda kv: -kv[1])[:top_n]]
    return result


NER_TYPES = ("PERSON", "ORG", "GPE", "NORP", "LOC", "EVENT", "WORK_OF_ART")


# Platform and store vocabulary that the model mistakes for named entities.
PLATFORM_TERMS = {
    "steam", "steam deck", "steam workshop", "steam achievements", "steam cloud",
    "steam trading cards", "steam remote play", "early access", "discord", "twitch",
    "youtube", "controller", "gamepad", "windows", "microsoft windows", "mac", "macos",
    "os x", "linux", "pc", "ios", "android", "xbox", "xbox one", "xbox 360",
    "xbox series x", "xbox series x/s", "xbox series", "playstation", "playstation 2",
    "playstation 3", "playstation 4", "playstation 5", "playstation vita", "ps4", "ps5",
    "nintendo switch", "nintendo switch 2", "switch", "wii", "wii u", "nintendo 3ds",
    "nintendo ds", "game boy", "game boy advance", "stadia", "oculus", "vr",
}


def clean_entity(text, label, common_words):
    """Normalize an entity and drop typical noise of promotional text:
    invisible characters, acronyms (RPG, FPS, UI) and capitalized common
    words at the start of bullet points (Jump, Unlock)."""
    text = INVISIBLE_RE.sub("", text)
    text = " ".join(text.split()).strip(" .,;:!?&*+/|-–—\"'()[]")
    text = re.sub(r"^(the|The) ", "", text)
    if len(text) < 3 or not re.search(r"[A-Za-z]", text):
        return None
    if text.isupper() and len(text) <= 4:
        return None
    if text.lower() in PLATFORM_TERMS:
        return None
    # Capitalized common words (e.g. "Jump" at the start of a bullet point) are
    # tagged as PERSON or ORG; place and nationality types are kept as they are.
    if label in ("PERSON", "ORG") and " " not in text and text.lower() in common_words:
        return None
    return text


def run_ner(samples, common_words):
    """samples: {source: [texts]}. Returns per-source document coverage per
    entity type and the most frequent entities over all sources."""
    try:
        import spacy
        nlp = spacy.load("en_core_web_sm", disable=["lemmatizer"])
    except (ImportError, OSError):
        print("  spaCy model not available, skipping NER "
              "(pip install spacy && python -m spacy download en_core_web_sm)")
        return None

    entities = defaultdict(Counter)
    documents_with = {}
    for source, texts in samples.items():
        coverage = Counter()
        for doc in nlp.pipe((INVISIBLE_RE.sub(" ", t)[:3000] for t in texts), batch_size=64):
            seen = set()
            for ent in doc.ents:
                if ent.label_ not in NER_TYPES:
                    continue
                text = clean_entity(ent.text, ent.label_, common_words)
                if text is None:
                    continue
                entities[ent.label_][text] += 1
                seen.add(ent.label_)
            coverage.update(seen)
        documents_with[source] = dict(coverage)
    return {
        "sample_sizes": {source: len(texts) for source, texts in samples.items()},
        "documents_with_label": documents_with,
        "top_entities": {label: entities[label].most_common(8) for label in NER_TYPES},
    }


def main():
    source = LINKED if os.path.exists(LINKED) else STEAM_CLEAN
    print(f"Reading {source}")

    total = 0
    lengths = defaultdict(list)
    coverage = Counter()
    platforms = Counter()
    genres = Counter()
    tags = Counter()
    years = Counter()
    tags_per_game = []
    reviews = []
    description_tf = Counter()
    description_df = Counter()
    wikipedia_tf = Counter()
    genre_df = defaultdict(Counter)
    genre_docs = Counter()
    genre_lengths = defaultdict(list)
    ner_pool = []
    wiki_pool = []
    wikidata_fields = Counter()
    wikidata_values = defaultdict(Counter)
    example = None

    for game in read_jsonl(source):
        total += 1
        tokens = tokenize(game["description"])
        terms = content_terms(tokens)
        lengths["description"].append(len(game["description"].split()))
        lengths["short_description"].append(len((game.get("short_description") or "").split()))
        description_tf.update(terms)
        term_set = set(terms)
        description_df.update(term_set)
        ner_pool.append(game["description"])

        for genre in game.get("genres") or []:
            genres[genre] += 1
        for tag in game.get("tags") or {}:
            tags[tag] += 1
        tags_per_game.append(len(game.get("tags") or {}))
        if game.get("release_year"):
            years[game["release_year"]] += 1
        reviews.append(game.get("total_reviews") or 0)

        for field, flag in (("genres", game.get("genres")), ("tags", game.get("tags")),
                            ("release_date", game.get("release_date")),
                            ("metacritic", game.get("metacritic_score")),
                            ("reviews", game.get("total_reviews")),
                            ("wikidata", game.get("wikidata")),
                            ("wikipedia", game.get("wikipedia"))):
            if flag:
                coverage[field] += 1
        for platform in ("windows", "mac", "linux"):
            if game.get(platform):
                platforms[platform] += 1

        item = game.get("wikidata")
        if item:
            for field in WIKIDATA_FIELDS:
                if item.get(field):
                    wikidata_fields[field] += 1
                    wikidata_values[field].update(item[field])

        wiki = game.get("wikipedia")
        if wiki and all(wiki.get(f) for f in ("gameplay", "plot", "reception")):
            if example is None or (game.get("total_reviews") or 0) > example["total_reviews"]:
                example = {
                    "appid": game["appid"], "name": game["name"],
                    "release_date": game.get("release_date"),
                    "genres": game.get("genres"), "tags": list(game.get("tags") or {})[:6],
                    "total_reviews": game.get("total_reviews") or 0,
                    "positive_ratio": game.get("positive_ratio"),
                    "description": game["description"],
                    "wikidata": {k: item.get(k) for k in ("qid", "game_modes", "series",
                                                          "narrative_locations", "characters")} if item else None,
                    "wikipedia": {k: wiki.get(k) for k in ("title", "gameplay", "plot", "reception")},
                }

        if wiki:
            wiki_words = 0
            for field in WIKIPEDIA_FIELDS:
                words = len((wiki.get(field) or "").split())
                if words:
                    lengths[f"wikipedia_{field}"].append(words)
                wiki_words += words
            lengths["wikipedia_total"].append(wiki_words)
            wikipedia_tf.update(content_terms(tokenize(
                " ".join(wiki.get(field) or "" for field in WIKIPEDIA_FIELDS))))
            wiki_pool.append(" ".join(wiki.get(f) or "" for f in ("lead", "plot", "gameplay")))

        # Steam lists genres alphabetically, so there is no "primary" genre:
        # each game is counted in every genre it has.
        for genre in set(game.get("genres") or []):
            genre_df[genre].update(term_set)
            genre_docs[genre] += 1
            genre_lengths[genre].append(len(game["description"].split()))

    top_genres = [genre for genre, _ in genres.most_common()
                  if genre not in NON_CONTENT_GENRES][:TOP_GENRES]
    print("Computing distinctive terms per genre (weighted log-odds)...")
    keywords = distinctive_terms({g: genre_df[g] for g in top_genres}, description_df,
                                 genre_docs, total)

    print(f"Running NER on {NER_SAMPLE_SIZE} Steam descriptions "
          f"and {NER_SAMPLE_SIZE} Wikipedia articles...")
    random.seed(NER_SEED)
    samples = {"steam": random.sample(ner_pool, min(NER_SAMPLE_SIZE, len(ner_pool)))}
    if wiki_pool:
        samples["wikipedia"] = random.sample(wiki_pool, min(NER_SAMPLE_SIZE, len(wiki_pool)))
    common_words = {term for term, _ in description_tf.most_common(3000)}
    ner = run_ner(samples, common_words)

    all_tf = description_tf + wikipedia_tf
    hapax = sum(1 for count in all_tf.values() if count == 1)
    year_values = sorted(years.elements())

    stats = {
        "source": source,
        "documents": total,
        "coverage": dict(coverage),
        "platforms": dict(platforms),
        "lengths": {field: describe(values) for field, values in lengths.items()},
        "tags_per_game": describe(tags_per_game),
        "reviews": describe(reviews),
        "games_with_100_reviews": sum(1 for r in reviews if r >= 100),
        "years": {"min": year_values[0] if year_values else None,
                  "max": year_values[-1] if year_values else None,
                  "median": statistics.median(year_values) if year_values else None,
                  "counts": dict(sorted(years.items()))},
        "genres": dict(genres.most_common()),
        "top_tags": dict(tags.most_common(30)),
        "distinct_tags": len(tags),
        "vocabulary": {
            "description_tokens": sum(description_tf.values()),
            "wikipedia_tokens": sum(wikipedia_tf.values()),
            "unique_terms": len(all_tf),
            "hapax_share": hapax / len(all_tf) if all_tf else 0,
        },
        "top_terms_description": description_tf.most_common(30),
        "top_terms_wikipedia": wikipedia_tf.most_common(30),
        "term_frequencies": sorted(all_tf.values(), reverse=True),
        "genre_keywords": keywords,
        "genre_lengths": {g: describe(genre_lengths[g]) for g in top_genres},
        "ner": ner,
        "wikidata_fields": {f: wikidata_fields[f] for f in WIKIDATA_FIELDS},
        "wikidata_top_values": {f: wikidata_values[f].most_common(5) for f in WIKIDATA_FIELDS},
        "example_document": example,
    }

    with open(COLLECTION_STATS, "w", encoding="utf-8") as file:
        json.dump(stats, file, indent=1, ensure_ascii=False)

    write_latex(stats, load_json(PROCESSING_STATS), load_json(LINK_STATS))

    # Small summary kept next to the report (data/ is not versioned).
    summary = {k: v for k, v in stats.items() if k != "term_frequencies"}
    summary["processing"] = load_json(PROCESSING_STATS)
    summary["linking"] = load_json(LINK_STATS)
    with open("report/collection_summary.json", "w", encoding="utf-8") as file:
        json.dump(summary, file, indent=1, ensure_ascii=False)

    print("\n=== CHARACTERIZATION COMPLETE ===")
    print(f"Documents: {total:,}")
    for field, value in stats["lengths"].items():
        print(f"  {field}: mean {value['mean']:.1f}, median {value['median']:.0f} words (n={value['count']:,})")
    print(f"Unique terms: {stats['vocabulary']['unique_terms']:,}")
    print(f"Output: {COLLECTION_STATS}, {REPORT_STATS_TEX}, {TABLES_DIR}/")


# ---------------------------------------------------------------- LaTeX output

def num(value, decimals=0):
    if value is None:
        return "--"
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "{,}")


def pct(part, whole):
    return num(100 * part / whole, 1) if whole else "--"


SAFE_EXTRA = set("–—‘’“”…™®©")


def esc(text):
    """Escape LaTeX specials and drop characters pdfLaTeX cannot typeset
    (emoji, invisible spacing characters, non-Latin scripts)."""
    text = "".join(ch for ch in str(text) if ord(ch) < 0x250 or ch in SAFE_EXTRA)
    text = text.replace("\\", " ").replace("~", " ").replace("^", " ")
    return re.sub(r"([&%$#_{}])", r"\\\1", text)


def write_latex(stats, processing, linking):
    os.makedirs(TABLES_DIR, exist_ok=True)
    total = stats["documents"]
    cov = stats["coverage"]
    lengths = stats["lengths"]
    vocab = stats["vocabulary"]

    macros = {
        "numRawGames": num(processing.get("raw_games")),
        "numNoDescription": num(processing.get("removed_no_description")),
        "numShortDescription": num(processing.get("removed_short_description")),
        "numNonEnglish": num(processing.get("removed_non_english")),
        "numDuplicates": num(processing.get("removed_duplicate_description")),
        "numMinWords": num(processing.get("min_words", 20)),
        "numDocuments": num(total),
        "numWikidata": num(cov.get("wikidata", 0)),
        "pctWikidata": pct(cov.get("wikidata", 0), total),
        "numWikipedia": num(cov.get("wikipedia", 0)),
        "pctWikipedia": pct(cov.get("wikipedia", 0), total),
        "numMultiItems": num(linking.get("appids_with_multiple_items")),
        "pctGenres": pct(cov.get("genres", 0), total),
        "pctTags": pct(cov.get("tags", 0), total),
        "pctMetacritic": pct(cov.get("metacritic", 0), total),
        "pctReleaseDate": pct(cov.get("release_date", 0), total),
        "numDistinctGenres": num(len(stats["genres"])),
        "numDistinctTags": num(stats["distinct_tags"]),
        "meanTagsPerGame": num(stats["tags_per_game"]["mean"], 1),
        "meanDescWords": num(lengths["description"]["mean"]),
        "medianDescWords": num(lengths["description"]["median"]),
        "meanWikiWords": num(lengths.get("wikipedia_total", {}).get("mean", 0)),
        "medianWikiWords": num(lengths.get("wikipedia_total", {}).get("median", 0)),
        "numDescTokens": num(vocab["description_tokens"]),
        "numWikiTokens": num(vocab["wikipedia_tokens"]),
        "numUniqueTerms": num(vocab["unique_terms"]),
        "pctHapax": num(100 * vocab["hapax_share"], 1),
        "minYear": str(stats["years"]["min"]),
        "maxYear": str(stats["years"]["max"]),
        "medianYear": str(int(stats["years"]["median"])) if stats["years"]["median"] else "--",
        "numPopular": num(stats["games_with_100_reviews"]),
        "pctPopular": pct(stats["games_with_100_reviews"], total),
        "pctWindows": pct(stats["platforms"].get("windows", 0), total),
        "pctMac": pct(stats["platforms"].get("mac", 0), total),
        "pctLinux": pct(stats["platforms"].get("linux", 0), total),
        "numNerSample": num((stats["ner"] or {}).get("sample_sizes", {}).get("steam", 0)),
        "pctWikiGameplay": pct(lengths.get("wikipedia_gameplay", {}).get("count", 0), cov.get("wikipedia", 0)),
        "pctWikiPlot": pct(lengths.get("wikipedia_plot", {}).get("count", 0), cov.get("wikipedia", 0)),
        "pctWikiReception": pct(lengths.get("wikipedia_reception", {}).get("count", 0), cov.get("wikipedia", 0)),
        "pctWikiAddedText": num(100 * vocab["wikipedia_tokens"] / vocab["description_tokens"], 0)
                            if vocab["description_tokens"] else "--",
        "ratioWikiSteam": num(lengths.get("wikipedia_total", {}).get("median", 0)
                              / max(lengths["description"]["median"], 1), 1),
        "pctWikidataGenre": pct(stats["wikidata_fields"].get("genres", 0), cov.get("wikidata", 0)),
        "pctWikidataLocation": pct(stats["wikidata_fields"].get("narrative_locations", 0), cov.get("wikidata", 0)),
        "pctWikidataSeries": pct(stats["wikidata_fields"].get("series", 0), cov.get("wikidata", 0)),
    }
    with open(REPORT_STATS_TEX, "w", encoding="utf-8") as file:
        file.write("% Generated by src/characterize.py -- do not edit by hand.\n")
        for name, value in macros.items():
            file.write(f"\\newcommand{{\\{name}}}{{{value}}}\n")

    # Table: pipeline steps
    rows = [
        ("Raw games (\\texttt{games.json})", processing.get("raw_games")),
        ("-- without description", processing.get("removed_no_description")),
        (f"-- description $<$ {processing.get('min_words', 20)} words", processing.get("removed_short_description")),
        ("-- non-English description", processing.get("removed_non_english")),
        ("-- duplicate description", processing.get("removed_duplicate_description")),
        ("Final documents", total),
        ("\\quad linked to Wikidata", cov.get("wikidata", 0)),
        ("\\quad linked to Wikipedia", cov.get("wikipedia", 0)),
    ]
    with open(f"{TABLES_DIR}/pipeline_counts.tex", "w", encoding="utf-8") as file:
        file.write("\\begin{tabular}{lr}\n\\toprule\nStep & Games \\\\\n\\midrule\n")
        for label, value in rows:
            file.write(f"{label} & {num(value)} \\\\\n")
        file.write("\\bottomrule\n\\end{tabular}\n")

    # Table: text fields
    field_rows = [("Steam description", "description"), ("Steam short description", "short_description")]
    field_rows += [(f"Wikipedia {f}", f"wikipedia_{f}") for f in ("lead", "gameplay", "plot", "development", "reception")]
    with open(f"{TABLES_DIR}/text_fields.tex", "w", encoding="utf-8") as file:
        file.write("\\begin{tabular}{lrrr}\n\\toprule\nField & Docs & Mean & Median \\\\\n\\midrule\n")
        for label, key in field_rows:
            value = lengths.get(key)
            if value and value["count"]:
                file.write(f"{label} & {num(value['count'])} & {num(value['mean'])} & {num(value['median'])} \\\\\n")
        file.write("\\bottomrule\n\\end{tabular}\n")

    # Table: genre keywords
    with open(f"{TABLES_DIR}/genre_keywords.tex", "w", encoding="utf-8") as file:
        file.write("\\begin{tabular}{@{}lp{6.0cm}@{}}\n\\toprule\nGenre & Most distinctive description terms \\\\\n\\midrule\n")
        for genre, terms in stats["genre_keywords"].items():
            file.write(f"{esc(genre)} & {esc(', '.join(terms[:6]))} \\\\\n")
        file.write("\\bottomrule\n\\end{tabular}\n")

    # Table: Wikidata properties
    linked = cov.get("wikidata", 0)
    names = {"genres": "genre (P136)", "game_modes": "game mode (P404)",
             "platforms": "platform (P400)", "engines": "engine (P408)",
             "country_of_origin": "country (P495)", "series": "series (P179)",
             "narrative_locations": "setting (P840)",
             "characters": "characters (P674)"}
    with open(f"{TABLES_DIR}/wikidata_fields.tex", "w", encoding="utf-8") as file:
        file.write("\\begin{tabular}{@{}lrl@{}}\n\\toprule\nProperty & Items & Most frequent values \\\\\n\\midrule\n")
        for field, label in names.items():
            count = stats["wikidata_fields"].get(field, 0)
            top = ", ".join(v for v, _ in stats["wikidata_top_values"].get(field, [])[:2])
            top = top if len(top) <= 30 else top.split(", ")[0]
            file.write(f"{label} & {pct(count, linked)}\\% & {esc(top)} \\\\\n")
        file.write("\\bottomrule\n\\end{tabular}\n")

    # Example document (abridged)
    doc = stats.get("example_document")
    if doc:
        def short(text, words=14):
            parts = (text or "").split()
            return " ".join(parts[:words]) + (" ..." if len(parts) > words else "")
        lines = [
            ("appid / name", f"{doc['appid']} / {doc['name']}"),
            ("release\\_date", doc.get("release_date") or "--"),
            ("genres", ", ".join(doc.get("genres") or [])),
            ("tags (top 4)", ", ".join((doc.get("tags") or [])[:4])),
            ("reviews", f"{doc['total_reviews']:,} ({100 * (doc.get('positive_ratio') or 0):.0f}\\% positive)"),
            ("description", short(doc["description"])),
        ]
        if doc.get("wikidata"):
            wd = doc["wikidata"]
            lines.append(("wikidata", f"{wd['qid']}; modes: {', '.join((wd.get('game_modes') or [])[:2])}; "
                                      f"series: {', '.join(wd.get('series') or []) or '--'}"))
        for field in ("gameplay", "plot", "reception"):
            lines.append((f"wikipedia.{field}", short(doc["wikipedia"].get(field), 10)))
        with open(f"{TABLES_DIR}/example_document.tex", "w", encoding="utf-8") as file:
            file.write("\\begin{tabular}{@{}p{2.4cm}p{5.5cm}@{}}\n\\toprule\n")
            for key, value in lines:
                key = key if "\\_" in key else esc(key)
                value = value if "\\%" in value else esc(value)
                file.write(f"\\texttt{{{key}}} & {value} \\\\\n")
            file.write("\\bottomrule\n\\end{tabular}\n")

    # Table: named entities
    ner = stats["ner"]
    if ner:
        sizes = ner["sample_sizes"]
        steam = ner["documents_with_label"].get("steam", {})
        wiki = ner["documents_with_label"].get("wikipedia", {})
        with open(f"{TABLES_DIR}/ner.tex", "w", encoding="utf-8") as file:
            file.write("\\begin{tabular}{@{}lrrp{3.9cm}@{}}\n\\toprule\n"
                       "Type & Steam & Wiki. & Most frequent entities \\\\\n\\midrule\n")
            for label in ("PERSON", "ORG", "GPE", "NORP", "LOC", "EVENT"):
                top = ", ".join(name for name, _ in ner["top_entities"].get(label, [])[:3])
                file.write(f"{label} & {pct(steam.get(label, 0), sizes.get('steam', 0))}\\% & "
                           f"{pct(wiki.get(label, 0), sizes.get('wikipedia', 0))}\\% & {esc(top)} \\\\\n")
            file.write("\\bottomrule\n\\end{tabular}\n")


if __name__ == "__main__":
    main()
