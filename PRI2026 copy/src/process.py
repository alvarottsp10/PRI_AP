"""Clean the Steam Games Dataset into the base document collection.

Input:  data/raw/games.json (Steam Games Dataset, FronkonGames, Kaggle)
Output: data/processed/games_clean.jsonl
        data/processed/processing_stats.json

Steps, in order (each removal is counted):
  1. description = about_the_game, falling back to detailed_description
  2. clean text: strip HTML tags, unescape HTML entities, collapse whitespace
  3. drop games without description
  4. drop games whose description has fewer than MIN_WORDS words
  5. detect the description language; drop non-English (unless --all-languages)
  6. drop exact duplicate descriptions (keeps the lowest appid)
  7. normalize release dates to ISO 8601, derive review metrics
"""

import argparse
import hashlib
import html
import json
import re
from datetime import datetime
from decimal import Decimal

import ijson
import py3langid

from common import PROCESSING_STATS, STEAM_CLEAN, STEAM_RAW, write_jsonl


MIN_WORDS = 20
LANGUAGE_SAMPLE_CHARS = 1500
DATE_FORMATS = ("%b %d, %Y", "%d %b, %Y", "%B %d, %Y", "%d %B, %Y", "%b %Y", "%B %Y", "%Y")


def clean_text(text):
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = text.replace(" ", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    return text.strip()


def to_plain(value):
    """ijson yields Decimal for numbers; convert recursively for json.dumps."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, list):
        return [to_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: to_plain(item) for key, item in value.items()}
    return value


def parse_date(raw):
    if not raw:
        return None
    raw = raw.strip()
    for fmt in DATE_FORMATS:
        try:
            parsed = datetime.strptime(raw, fmt)
        except ValueError:
            continue
        # Month-only or year-only dates keep only the known precision.
        if fmt in ("%b %Y", "%B %Y"):
            return parsed.strftime("%Y-%m")
        if fmt == "%Y":
            return parsed.strftime("%Y")
        return parsed.strftime("%Y-%m-%d")
    return None


def description_key(text):
    normalized = re.sub(r"\W+", " ", text.lower()).strip()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()


def build_document(appid, game, description, language):
    positive = to_plain(game.get("positive")) or 0
    negative = to_plain(game.get("negative")) or 0
    reviews = positive + negative
    raw_date = game.get("release_date")
    release_date = parse_date(raw_date)
    tags = to_plain(game.get("tags") or {})
    if isinstance(tags, list):  # some versions store tags as a plain list
        tags = {tag: 0 for tag in tags}

    return {
        "appid": str(appid),
        "name": (game.get("name") or "").strip(),
        "description": description,
        "short_description": clean_text(game.get("short_description")),
        "language": language,
        "release_date": release_date,
        "release_date_raw": raw_date,
        "release_year": int(release_date[:4]) if release_date else None,
        "developers": game.get("developers") or [],
        "publishers": game.get("publishers") or [],
        "genres": game.get("genres") or [],
        "categories": game.get("categories") or [],
        "tags": dict(sorted(tags.items(), key=lambda item: -item[1])),
        "supported_languages": game.get("supported_languages") or [],
        "windows": bool(game.get("windows")),
        "mac": bool(game.get("mac")),
        "linux": bool(game.get("linux")),
        "price": to_plain(game.get("price")),
        "required_age": to_plain(game.get("required_age")),
        "metacritic_score": to_plain(game.get("metacritic_score")) or None,
        "positive": positive,
        "negative": negative,
        "total_reviews": reviews,
        "positive_ratio": round(positive / reviews, 4) if reviews else None,
        "recommendations": to_plain(game.get("recommendations")),
        "estimated_owners": game.get("estimated_owners"),
        "average_playtime_forever": to_plain(game.get("average_playtime_forever")),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-languages", action="store_true",
                        help="keep non-English descriptions")
    args = parser.parse_args()

    stats = {
        "raw_games": 0,
        "removed_no_description": 0,
        "removed_short_description": 0,
        "removed_non_english": 0,
        "removed_duplicate_description": 0,
        "unparsed_release_dates": 0,
        "languages_detected": {},
        "final_documents": 0,
        "min_words": MIN_WORDS,
        "english_only": not args.all_languages,
    }

    candidates = []
    with open(STEAM_RAW, "rb") as file:
        for appid, game in ijson.kvitems(file, ""):
            stats["raw_games"] += 1

            description = clean_text(
                game.get("about_the_game") or game.get("detailed_description")
            )
            if not description:
                stats["removed_no_description"] += 1
                continue
            if len(description.split()) < MIN_WORDS:
                stats["removed_short_description"] += 1
                continue

            language, _ = py3langid.classify(description[:LANGUAGE_SAMPLE_CHARS])
            stats["languages_detected"][language] = (
                stats["languages_detected"].get(language, 0) + 1
            )
            if language != "en" and not args.all_languages:
                stats["removed_non_english"] += 1
                continue

            candidates.append(build_document(appid, game, description, language))

            if stats["raw_games"] % 20000 == 0:
                print(f"  {stats['raw_games']:,} games read")

    # Deduplicate on normalized description; the oldest appid is kept.
    candidates.sort(key=lambda doc: int(doc["appid"]) if doc["appid"].isdigit() else 0)
    seen = set()
    documents = []
    for document in candidates:
        key = description_key(document["description"])
        if key in seen:
            stats["removed_duplicate_description"] += 1
            continue
        seen.add(key)
        if document["release_date_raw"] and not document["release_date"]:
            stats["unparsed_release_dates"] += 1
        documents.append(document)

    stats["final_documents"] = write_jsonl(STEAM_CLEAN, documents)
    stats["languages_detected"] = dict(
        sorted(stats["languages_detected"].items(), key=lambda item: -item[1])
    )
    with open(PROCESSING_STATS, "w", encoding="utf-8") as file:
        json.dump(stats, file, indent=2)

    print("\n=== STEAM PROCESSING COMPLETE ===")
    for key, value in stats.items():
        if key != "languages_detected":
            print(f"{key}: {value:,}" if isinstance(value, int) and not isinstance(value, bool) else f"{key}: {value}")
    top = list(stats["languages_detected"].items())[:8]
    print("languages (top 8):", ", ".join(f"{lang}={count:,}" for lang, count in top))
    print(f"Output: {STEAM_CLEAN}")


if __name__ == "__main__":
    main()
