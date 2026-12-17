"""Collect Wikidata entities linked to Steam games.

Linking key: Wikidata property P1733 (Steam application ID), which stores the
same appid used as key in the Steam Games Dataset.

All data is obtained with a few SPARQL queries (one per property) instead of
per-item API calls: ~100k items would otherwise mean thousands of requests and
several GB of unused statements.

Steps
  1. SPARQL: every item with P1733, its English label and Wikipedia article.
  2. Keep only items whose appid is in the Steam collection (games_clean.jsonl).
  3. SPARQL per property: values (truthy statements) with their English labels.

Output: data/raw/wikidata_games.jsonl (one line per Wikidata item)
"""

import os
from collections import defaultdict
from urllib.parse import unquote

from common import (
    STEAM_CLEAN, WIKIDATA_RAW, get_json, make_session, read_jsonl, write_jsonl,
)


SPARQL_URL = "https://query.wikidata.org/sparql"
ENWIKI_PREFIX = "https://en.wikipedia.org/wiki/"

# Queries are kept small (labels fetched separately) to stay under the
# 60-second limit of the Wikidata Query Service.
# Two separate queries (Steam IDs, then Wikipedia articles) keep each response
# small enough not to be cut by the query service.
ITEMS_QUERY = """
SELECT ?item ?appid WHERE {
  ?item wdt:P1733 ?appid .
}
"""

ARTICLES_QUERY = """
SELECT ?item ?article WHERE {
  ?item wdt:P1733 [] .
  ?article schema:about ?item ;
           schema:isPartOf <https://en.wikipedia.org/> .
}
"""

VALUES_QUERY = """
SELECT ?item ?value WHERE {
  ?item wdt:P1733 [] ;
        wdt:%s ?value .
}
"""

LABELS_QUERY = """
SELECT ?entity ?label WHERE {
  VALUES ?entity { %s }
  ?entity rdfs:label ?label .
  FILTER(LANG(?label) = "en")
}
"""
LABEL_BATCH = 400

DATE_QUERY = """
SELECT ?item (MIN(?date) AS ?first) WHERE {
  ?item wdt:P1733 [] ;
        wdt:P577 ?date .
}
GROUP BY ?item
"""

# Statements kept from each item: output field -> Wikidata property
PROPERTIES = {
    "genres": "P136",              # genre
    "game_modes": "P404",          # game mode
    "series": "P179",              # part of the series
    "developers": "P178",          # developer
    "publishers": "P123",          # publisher
    "platforms": "P400",           # platform
    "engines": "P408",             # software engine
    "country_of_origin": "P495",   # country of origin
    "narrative_locations": "P840", # narrative location
    "characters": "P674",          # characters
    "main_subjects": "P921",       # main subject
}


def sparql(session, query):
    payload = get_json(
        session, SPARQL_URL, method="POST",
        data={"query": query, "format": "json"},
    )
    return payload["results"]["bindings"]


def qid(uri):
    return uri.rsplit("/", 1)[-1]


def query_items(session):
    print("Querying items with a Steam application ID (P1733)...")
    rows = sparql(session, ITEMS_QUERY)
    items = {}
    for row in rows:
        item_id = qid(row["item"]["value"])
        item = items.setdefault(item_id, {
            "qid": item_id, "appids": set(), "label": None, "enwiki_title": None,
        })
        item["appids"].add(row["appid"]["value"].strip())
    print(f"  {len(rows):,} rows, {len(items):,} items")

    print("Querying their English Wikipedia articles...")
    rows = sparql(session, ARTICLES_QUERY)
    for row in rows:
        item = items.get(qid(row["item"]["value"]))
        url = row["article"]["value"]
        if item and url.startswith(ENWIKI_PREFIX):
            item["enwiki_title"] = unquote(url[len(ENWIKI_PREFIX):]).replace("_", " ")
    print(f"  {len(rows):,} items with an English article")
    return items


def query_labels(session, ids):
    labels = {}
    ids = sorted(ids)
    for start in range(0, len(ids), LABEL_BATCH):
        batch = " ".join(f"wd:{i}" for i in ids[start:start + LABEL_BATCH])
        for row in sparql(session, LABELS_QUERY % batch):
            labels[qid(row["entity"]["value"])] = row["label"]["value"]
        done = min(start + LABEL_BATCH, len(ids))
        if (start // LABEL_BATCH) % 25 == 0 or done == len(ids):
            print(f"  {done:,}/{len(ids):,} labels")
    return labels


def load_steam_appids():
    if not os.path.exists(STEAM_CLEAN):
        print(f"  {STEAM_CLEAN} not found, keeping all items")
        return None
    return {str(game["appid"]) for game in read_jsonl(STEAM_CLEAN)}


def main():
    session = make_session()

    items = query_items(session)

    steam_appids = load_steam_appids()
    if steam_appids is not None:
        for item in items.values():
            item["appids"] &= steam_appids
        items = {key: item for key, item in items.items() if item["appids"]}
        print(f"  {len(items):,} items match games in the Steam collection")

    values = {field: defaultdict(list) for field in PROPERTIES}
    for field, prop in PROPERTIES.items():
        print(f"Querying {field} ({prop})...")
        rows = sparql(session, VALUES_QUERY % prop)
        seen = set()
        for row in rows:
            item_id = qid(row["item"]["value"])
            if item_id not in items or row["value"]["type"] != "uri":
                continue
            value_id = qid(row["value"]["value"])
            if (item_id, value_id) in seen:
                continue
            seen.add((item_id, value_id))
            values[field][item_id].append(value_id)
        print(f"  {len(rows):,} rows, {len(values[field]):,} linked items have it")

    value_ids = {v for field in values.values() for vs in field.values() for v in vs}
    print(f"Querying labels of {len(items):,} items and {len(value_ids):,} values...")
    labels = query_labels(session, set(items) | value_ids)
    for item_id, item in items.items():
        item["label"] = labels.get(item_id)

    print("Querying publication dates (P577)...")
    dates = {}
    for row in sparql(session, DATE_QUERY):
        item_id = qid(row["item"]["value"])
        if item_id in items and "first" in row:
            dates[item_id] = row["first"]["value"].lstrip("+")[:10]

    def records():
        for item_id in sorted(items, key=lambda key: int(key[1:])):
            item = items[item_id]
            record = {
                "qid": item_id,
                "label": item["label"],
                "appids": sorted(item["appids"], key=lambda a: int(a) if a.isdigit() else 0),
                "enwiki_title": item["enwiki_title"],
                "publication_date": dates.get(item_id),
            }
            for field in PROPERTIES:
                record[field] = [
                    {"qid": value, "label": labels.get(value)}
                    for value in values[field].get(item_id, [])
                ]
            yield record

    count = write_jsonl(WIKIDATA_RAW, records())
    with_article = sum(1 for item in items.values() if item["enwiki_title"])

    print("\n=== WIKIDATA COLLECTION COMPLETE ===")
    print(f"Items: {count:,}")
    print(f"Items with English Wikipedia article: {with_article:,}")
    print(f"Output: {WIKIDATA_RAW}")


if __name__ == "__main__":
    main()