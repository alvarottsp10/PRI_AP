"""Build the pool of results to judge by hand.

For each information need, the top 10 results of every setup are merged
(pooling). Each game appears once, in a random order and without saying which
setup returned it, so the judge is not influenced by the rank or the setup.

Input:  evaluation/runs/*.json (from solr_query.py)
Output: evaluation/judgments.csv  (fill the "relevant" column with 1 or 0)

The CSV uses ";" so that it opens correctly in Excel with Portuguese settings.
Judgments already in the file are kept when the pool is rebuilt.
"""

import csv
import glob
import json
import os
import random

import requests


SOLR_URL = "http://localhost:8983/solr"
CORE = "games_english"
NEEDS = "evaluation/information_needs.json"
OUTPUT = "evaluation/judgments.csv"
FIELDS = ["need", "appid", "name", "steam_url", "genres", "tags", "linux",
          "positive_ratio", "short_description", "relevant"]
DEPTH = 10



def detect_delimiter(file):
    """Excel (PT) saves with ";", Numbers and Google Sheets with ","."""
    header = file.readline()
    file.seek(0)
    return ";" if header.count(";") > header.count(",") else ","

def read_existing():
    if not os.path.exists(OUTPUT):
        return {}
    with open(OUTPUT, encoding="utf-8-sig", newline="") as file:
        return {(row["need"], row["appid"]): row["relevant"]
                for row in csv.DictReader(file, delimiter=detect_delimiter(file))}


def game_details(ids):
    if not ids:
        return {}
    response = requests.get(f"{SOLR_URL}/{CORE}/select", params={
        "q": "id:(" + " OR ".join(ids) + ")",
        "fl": "id,name,genres,tags,linux,positive_ratio,short_description",
        "rows": len(ids),
    }, timeout=60)
    response.raise_for_status()
    return {doc["id"]: doc for doc in response.json()["response"]["docs"]}


def main():
    with open(NEEDS, encoding="utf-8") as file:
        needs = json.load(file)
    runs = [json.load(open(path, encoding="utf-8"))
            for path in sorted(glob.glob("evaluation/runs/*.json"))]
    existing = read_existing()
    random.seed(42)

    rows = []
    for need in needs:
        ids = []
        for run in runs:
            for result in run[need["id"]]["results"][:DEPTH]:
                if result["id"] not in ids:
                    ids.append(result["id"])
        random.shuffle(ids)
        details = game_details(ids)
        for appid in ids:
            doc = details.get(appid, {})
            rows.append({
                "need": need["id"],
                "appid": appid,
                "name": doc.get("name", ""),
                "steam_url": f"https://store.steampowered.com/app/{appid}",
                "genres": ", ".join(doc.get("genres", [])),
                "tags": ", ".join(doc.get("tags", [])[:8]),
                "linux": doc.get("linux", ""),
                "positive_ratio": doc.get("positive_ratio", ""),
                "short_description": doc.get("short_description", ""),
                "relevant": existing.get((need["id"], appid), ""),
            })
        print(f"{need['id']}: {len(ids)} games to judge")

    with open(OUTPUT, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {OUTPUT} ({len(rows)} rows). Fill 'relevant' with 1 or 0.")


if __name__ == "__main__":
    main()