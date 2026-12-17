"""Create a Solr core, load its schema and index the game documents.

Input:  data/processed/games_linked.jsonl (one document per game)
        solr/schema_<name>.json            (field types, fields, copy fields)

Usage (Solr must be running in the Docker container "pri_solr"):
  python src/solr_index.py --core games_simple  --schema solr/schema_simple.json
  python src/solr_index.py --core games_english --schema solr/schema_english.json

Steps
  1. delete the core if it already exists and create it again (clean start)
  2. send the schema to the Schema API
  3. convert each game to a flat Solr document and send them in batches
  4. commit and print the number of indexed documents
"""

import argparse
import json
import subprocess
import sys
import time

import requests

from common import LINKED, read_jsonl


SOLR_URL = "http://localhost:8983/solr"
CONTAINER = "pri_solr"
BATCH_SIZE = 5000


def to_solr(game):
    """Map one linked game to the fields defined in the schema."""
    wikidata = game.get("wikidata") or {}
    wikipedia = game.get("wikipedia") or {}
    doc = {
        "id": game["appid"],
        "name": game.get("name"),
        "description": game.get("description"),
        "short_description": game.get("short_description"),
        "developers": game.get("developers"),
        "publishers": game.get("publishers"),
        "genres": game.get("genres"),
        "tags": list(game.get("tags") or {}),
        "release_year": game.get("release_year"),
        "price": game.get("price"),
        "windows": game.get("windows"),
        "mac": game.get("mac"),
        "linux": game.get("linux"),
        "positive": game.get("positive"),
        "negative": game.get("negative"),
        "total_reviews": game.get("total_reviews"),
        "positive_ratio": game.get("positive_ratio"),
        "metacritic_score": game.get("metacritic_score"),
        "game_modes": wikidata.get("game_modes"),
        "series": wikidata.get("series"),
        "has_wikipedia": bool(wikipedia),
        "wiki_title": wikipedia.get("title"),
        "wiki_lead": wikipedia.get("lead"),
        "wiki_gameplay": wikipedia.get("gameplay"),
        "wiki_plot": wikipedia.get("plot"),
        "wiki_reception": wikipedia.get("reception"),
    }
    if game.get("release_date"):
        doc["release_date"] = game["release_date"] + "T00:00:00Z"
    # Solr rejects nulls in typed fields, so empty values are left out.
    return {key: value for key, value in doc.items() if value not in (None, "", [])}


def docker(*args):
    command = ["docker", "exec", CONTAINER, "solr", *args]
    result = subprocess.run(command, capture_output=True, text=True)
    return result.returncode, (result.stdout + result.stderr).strip()


def core_exists(core):
    """True if the core exists. Works in both Solr modes: standalone (cores)
    and SolrCloud, the default of the solr:10 Docker image (collections)."""
    status = requests.get(f"{SOLR_URL}/admin/cores",
                          params={"action": "STATUS", "core": core}, timeout=30).json()
    if status.get("status", {}).get(core):
        return True
    listing = requests.get(f"{SOLR_URL}/admin/collections",
                           params={"action": "LIST"}, timeout=30)
    return listing.ok and core in listing.json().get("collections", [])


def recreate_core(core):
    if core_exists(core):
        print(f"Deleting existing core '{core}'...")
        docker("delete", "-c", core)
    print(f"Creating core '{core}'...")
    code, output = docker("create_core", "-c", core)
    if code != 0:  # newer Solr versions only have "solr create"
        code, output = docker("create", "-c", core)
    if code != 0 or not core_exists(core):
        sys.exit(f"Could not create core '{core}':\n{output}")


def load_schema(core, schema_path):
    with open(schema_path, encoding="utf-8") as file:
        schema = json.load(file)
    response = requests.post(f"{SOLR_URL}/{core}/schema", json=schema, timeout=60)
    if response.status_code != 200:
        sys.exit(f"Schema error:\n{response.text}")
    print(f"Schema loaded from {schema_path}")


def index_documents(core):
    def post(batch):
        response = requests.post(f"{SOLR_URL}/{core}/update", json=batch, timeout=600)
        if response.status_code != 200:
            sys.exit(f"Indexing error:\n{response.text[:2000]}")

    start = time.time()
    batch, total = [], 0
    for game in read_jsonl(LINKED):
        batch.append(to_solr(game))
        if len(batch) == BATCH_SIZE:
            post(batch)
            total += len(batch)
            batch = []
            print(f"  {total:,} documents sent")
    if batch:
        post(batch)
        total += len(batch)

    requests.get(f"{SOLR_URL}/{core}/update", params={"commit": "true"}, timeout=600)
    found = requests.get(f"{SOLR_URL}/{core}/select",
                         params={"q": "*:*", "rows": 0}, timeout=60).json()
    print(f"Indexed {found['response']['numFound']:,} of {total:,} documents "
          f"in {time.time() - start:.0f} s")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--core", required=True)
    parser.add_argument("--schema", required=True)
    args = parser.parse_args()

    try:
        requests.get(f"{SOLR_URL}/admin/info/system", timeout=10)
    except requests.ConnectionError:
        sys.exit("Solr is not running. Start it with: make solr-start")

    recreate_core(args.core)
    load_schema(args.core, args.schema)
    index_documents(args.core)


if __name__ == "__main__":
    main()