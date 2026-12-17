"""Link the Steam collection with Wikidata and Wikipedia.

Inputs
  data/processed/games_clean.jsonl   (Steam Games Dataset, cleaned)
  data/raw/wikidata_games.jsonl      (Wikidata items with P1733)
  data/processed/wikipedia_clean.jsonl
Outputs
  data/processed/games_linked.jsonl  (one document per Steam game)
  data/processed/link_stats.json

Join keys
  Steam appid  == Wikidata P1733 (Steam application ID)
  Wikidata enwiki sitelink == Wikipedia article title
"""

import json
from collections import defaultdict

from common import (
    LINK_STATS, LINKED, STEAM_CLEAN, WIKIDATA_RAW, WIKIPEDIA_CLEAN, read_jsonl,
    write_jsonl,
)


WIKIDATA_LIST_FIELDS = (
    "genres", "game_modes", "series", "developers", "publishers", "platforms",
    "engines", "country_of_origin", "narrative_locations", "characters",
    "main_subjects",
)
WIKIPEDIA_TEXT_FIELDS = ("lead", "gameplay", "plot", "development", "reception", "other")


def load_wikidata():
    by_appid = defaultdict(list)
    for item in read_jsonl(WIKIDATA_RAW):
        for appid in item["appids"]:
            by_appid[str(appid)].append(item)
    return by_appid


def choose_item(items):
    """Several items can share an appid (e.g. a game and its remaster).
    Prefer the item with an English article, then the lowest QID."""
    return sorted(
        items,
        key=lambda item: (item.get("enwiki_title") is None, int(item["qid"][1:])),
    )[0]


def main():
    wikidata = load_wikidata()
    wikipedia = {page["requested_title"]: page for page in read_jsonl(WIKIPEDIA_CLEAN)}

    stats = {
        "steam_documents": 0,
        "linked_wikidata": 0,
        "linked_wikipedia": 0,
        "appids_with_multiple_items": 0,
        "wikipedia_sections": {field: 0 for field in WIKIPEDIA_TEXT_FIELDS},
        "steam_words": 0,
        "wikipedia_words": 0,
    }
    used_articles = set()

    def records():
        for game in read_jsonl(STEAM_CLEAN):
            stats["steam_documents"] += 1
            stats["steam_words"] += len((game.get("description") or "").split())

            document = dict(game)
            document["appid"] = str(game["appid"])
            document["wikidata"] = None
            document["wikipedia"] = None

            items = wikidata.get(document["appid"], [])
            if len(items) > 1:
                stats["appids_with_multiple_items"] += 1

            if items:
                item = choose_item(items)
                stats["linked_wikidata"] += 1
                document["wikidata"] = {
                    "qid": item["qid"],
                    "label": item["label"],
                    "publication_date": item["publication_date"],
                    **{
                        field: [value["label"] for value in item[field] if value["label"]]
                        for field in WIKIDATA_LIST_FIELDS
                    },
                }

                page = wikipedia.get(item.get("enwiki_title"))
                if page:
                    stats["linked_wikipedia"] += 1
                    stats["wikipedia_words"] += page["word_count"]
                    used_articles.add(page["title"])
                    for field in WIKIPEDIA_TEXT_FIELDS:
                        if page.get(field):
                            stats["wikipedia_sections"][field] += 1
                    document["wikipedia"] = {
                        "title": page["title"],
                        "pageid": page["pageid"],
                        "revid": page["revid"],
                        "url": "https://en.wikipedia.org/wiki/" + page["title"].replace(" ", "_"),
                        **{field: page.get(field, "") for field in WIKIPEDIA_TEXT_FIELDS},
                    }

            yield document

    write_jsonl(LINKED, records())

    total = stats["steam_documents"] or 1
    stats["articles_shared_by_several_games"] = (
        stats["linked_wikipedia"] - len(used_articles)
    )
    with open(LINK_STATS, "w", encoding="utf-8") as file:
        json.dump(stats, file, indent=2)

    print("\n=== LINKING COMPLETE ===")
    print(f"Steam documents: {stats['steam_documents']:,}")
    print(
        f"Linked to Wikidata: {stats['linked_wikidata']:,} "
        f"({stats['linked_wikidata'] / total * 100:.2f}%)"
    )
    print(
        f"Linked to Wikipedia: {stats['linked_wikipedia']:,} "
        f"({stats['linked_wikipedia'] / total * 100:.2f}%)"
    )
    print(f"Appids with several Wikidata items: {stats['appids_with_multiple_items']:,}")
    print("Wikipedia sections present:")
    for field, count in stats["wikipedia_sections"].items():
        print(f"  {field}: {count:,}")
    print(f"Words from Steam descriptions: {stats['steam_words']:,}")
    print(f"Words added from Wikipedia: {stats['wikipedia_words']:,}")
    print(f"Output: {LINKED}")


if __name__ == "__main__":
    main()
