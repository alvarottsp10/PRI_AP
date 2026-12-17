"""Run the information needs on each retrieval setup.

The query text (and the filters, when an information need has them) is the
same for every setup; only the setup parameters change, so the results of
the setups can be compared.

Inputs:  evaluation/information_needs.json
         solr/setup_*.json  (core + query parser parameters)
Outputs: evaluation/runs/<setup>.txt   (TREC format: qid Q0 docid rank score tag)
         evaluation/runs/<setup>.json  (same results with game names, for reading)

Usage:
  python src/solr_query.py                      # all needs, all setups
  python src/solr_query.py --setup solr/setup_boosted.json --q "cozy farming"
"""

import argparse
import glob
import json
import os

import requests


SOLR_URL = "http://localhost:8983/solr"
NEEDS = "evaluation/information_needs.json"
RUNS_DIR = "evaluation/runs"
SETUPS = sorted(glob.glob("solr/setup_*.json"))


def load(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def search(setup, query, filters=()):
    params = dict(setup["params"])
    params["q"] = query
    params["fq"] = list(filters)
    response = requests.get(f"{SOLR_URL}/{setup['core']}/select", params=params, timeout=60)
    response.raise_for_status()
    return response.json()["response"]


def print_results(title, response):
    print(f"\n{title}  ({response['numFound']:,} matches)")
    for rank, doc in enumerate(response["docs"], 1):
        print(f"  {rank:2}. {doc.get('name', '')[:60]:60}  {doc['score']:.2f}  id={doc['id']}")


def run_all():
    needs = load(NEEDS)
    os.makedirs(RUNS_DIR, exist_ok=True)
    for path in SETUPS:
        setup = load(path)
        trec_lines, readable = [], {}
        for need in needs:
            response = search(setup, need["query"], need.get("fq", []))
            print_results(f"[{setup['name']}] {need['id']} {need['title']}", response)
            readable[need["id"]] = {"query": need["query"], "fq": need.get("fq", []),
                                    "matches": response["numFound"], "results": []}
            for rank, doc in enumerate(response["docs"], 1):
                trec_lines.append(f"{need['id']} Q0 {doc['id']} {rank} {doc['score']:.4f} {setup['name']}")
                readable[need["id"]]["results"].append(
                    {"rank": rank, "id": doc["id"], "name": doc.get("name"), "score": doc["score"]})
        with open(f"{RUNS_DIR}/{setup['name']}.txt", "w", encoding="utf-8") as file:
            file.write("\n".join(trec_lines) + "\n")
        with open(f"{RUNS_DIR}/{setup['name']}.json", "w", encoding="utf-8") as file:
            json.dump(readable, file, indent=2, ensure_ascii=False)
        print(f"\nSaved {RUNS_DIR}/{setup['name']}.txt")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--setup", help="run a single free-text query on this setup")
    parser.add_argument("--q", help="free-text query (with --setup)")
    parser.add_argument("--fq", action="append", default=[], help="filter query, can repeat")
    args = parser.parse_args()

    if args.setup and args.q:
        setup = load(args.setup)
        print_results(f"[{setup['name']}] {args.q}", search(setup, args.q, args.fq))
    else:
        run_all()


if __name__ == "__main__":
    main()
