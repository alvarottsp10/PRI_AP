"""Query the final search system or generate all the evaluation runs.

Runs (written to evaluation/m3/runs/, TREC format plus a readable JSON):

  main runs, pooled to depth 20
    simple     Solr, lowercase-only core, name + description (M2 baseline)
    boosted    Solr, English core, more fields, weights and phrase boost (M2)
    dense      one MiniLM vector per game (title + description): semantic search
    passages   one vector per title and description passage, best passage per game
    hybrid     reciprocal rank fusion of simple and passages
    tuned      fusion of boosted_noname and passages: the best lexical ablation
               combined with the passage ranker

  ablation runs, pooled to depth 10 (each changes one thing)
    english_basic   simple fields on the English core       (analyzer only)
    simple_fields   boosted fields on the simple core       (fields and weights only)
    boosted_nopf    boosted without the phrase boost
    boosted_noname  boosted with name weight 1 instead of 3
    hybrid_dense    fusion of simple and dense              (passages in the fusion);
                    the final system, so it is pooled to depth 20
    hybrid_boosted  fusion of boosted and passages          (lexical input of the fusion)

Usage:
  python src/search_m3.py                                   # all runs
  python src/search_m3.py --method hybrid --q "co-op survival with friends"
  python src/search_m3.py --method passages --q "horror" --fq linux:true
"""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import requests

from semantic_index import INDEX, load_model, passages
from solr_query import NEEDS, load, print_results, search

ROOT = Path("evaluation/m3")
DEPTH = 10            # depth of the reported metrics
POOL_DEPTH = 20       # depth judged for the main runs
ABLATION_DEPTH = 10   # depth judged for the ablation runs
FUSION_DEPTH = 100    # candidates taken from each input of the fusion
RRF_K = 60

MAIN_RUNS = ("simple", "boosted", "dense", "passages", "hybrid", "tuned")
LEXICAL_ABLATIONS = ("english_basic", "simple_fields", "boosted_nopf", "boosted_noname")
FUSION_ABLATIONS = ("hybrid_dense", "hybrid_boosted")
ABLATION_RUNS = LEXICAL_ABLATIONS + FUSION_ABLATIONS
RUNS = MAIN_RUNS + ABLATION_RUNS


FINAL_RUN = "hybrid_dense"  # the final system: an ablation of hybrid, judged like a main run


def run_depth(name):
    return POOL_DEPTH if name in MAIN_RUNS or name == FINAL_RUN else ABLATION_DEPTH


def lexical_setup(name):
    if name in ("simple", "boosted"):
        return load(f"solr/setup_{name}.json")
    return load(f"solr/ablation/{name}.json")


def eligible(documents, filters):
    """Apply the same filters as Solr to the documents of the vector index."""
    mask = np.ones(len(documents), dtype=bool)
    for clause in filters:
        boolean = re.fullmatch(r"linux:(true|false)", clause)
        numeric = re.fullmatch(r"(positive_ratio|total_reviews):\[(\d+(?:\.\d+)?) TO \*\]", clause)
        if boolean:
            expected = boolean[1] == "true"
            current = [doc["linux"] is expected for doc in documents]
        elif numeric:
            field, lower = numeric[1], float(numeric[2])
            current = [doc[field] is not None and doc[field] >= lower for doc in documents]
        else:
            raise ValueError(f"Unsupported filter: {clause}")
        mask &= current
    return np.flatnonzero(mask)


class SemanticSearch:
    def __init__(self, path, device=None, benchmark=False):
        with np.load(path) as index:
            self.manifest = json.loads(index["manifest"].item())
            if benchmark and self.manifest["sample"]:
                raise ValueError("Benchmarking requires a full semantic index")
            self.single = index["single"]
            self.chunks = index["chunks"]
            self.chunk_starts = index["chunk_starts"]
        self.docs = self.manifest["documents"]
        self.model = load_model(self.manifest["model"], device, self.manifest["revision"])

    def encode(self, text):
        return self.model.encode([text], normalize_embeddings=True)[0]

    def search(self, query, candidates, depth, single=False):
        vector = self.encode(query)
        if single:
            scores = self.single @ vector
        else:
            passage_scores = self.chunks @ vector
            scores = np.maximum.reduceat(passage_scores, self.chunk_starts[:-1])
        scores = scores[candidates]
        order = np.argsort(-scores, kind="stable")[:depth]
        return [
            {"id": self.docs[candidates[i]]["id"],
             "name": self.docs[candidates[i]]["name"], "score": float(scores[i])}
            for i in order
        ]

    def best_passage(self, query, game):
        """The passage of a game closest to the query, to show why it was returned."""
        texts = [text for text in passages(game, self.model.tokenizer) if text]
        if len(texts) > 1 and game.get("name"):
            texts = texts[1:]  # show a description passage, not the title
        if not texts:
            return "", 0.0
        vectors = self.model.encode(texts, normalize_embeddings=True)
        scores = vectors @ self.encode(query)
        best = int(np.argmax(scores))
        return texts[best], float(scores[best])


def fuse(*rankings):
    """Reciprocal rank fusion: each ranking adds 1 / (k + rank) to a game."""
    scores = defaultdict(float)
    documents = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, 1):
            appid = str(doc["id"])
            documents[appid] = doc
            scores[appid] += 1 / (RRF_K + rank)
    return [
        {**documents[appid], "id": appid, "score": scores[appid]}
        for appid in sorted(scores, key=lambda appid: (-scores[appid], appid))
    ]


def lexical(setup, query, filters, depth):
    configured = {**setup, "params": {**setup["params"], "rows": depth}}
    return search(configured, query, filters)


def write_run(directory, name, results):
    readable, lines = {}, []
    for need, docs in results:
        qid = need["id"]
        readable[qid] = {"query": need["query"], "fq": need.get("fq", []), "results": []}
        for rank, doc in enumerate(docs[:run_depth(name)], 1):
            appid = str(doc["id"])
            lines.append(f"{qid} Q0 {appid} {rank} {doc['score']:.12g} {name}\n")
            readable[qid]["results"].append({"id": appid, "name": doc["name"],
                                             "score": doc["score"], "rank": rank})
    (directory / f"{name}.json").write_text(
        json.dumps(readable, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (directory / f"{name}.txt").write_text("".join(lines), encoding="utf-8")


def benchmark(engine, output):
    lexical_names = ("simple", "boosted") + LEXICAL_ABLATIONS
    setups = {name: lexical_setup(name) for name in lexical_names}
    for name in ("simple", "boosted"):
        count = lexical(setups[name], "*:*", [], 0)["numFound"]
        if count != len(engine.docs):
            raise ValueError(f"Solr {name} has {count} games, semantic index has {len(engine.docs)}")
    results = {name: [] for name in RUNS}
    for need in load(NEEDS):
        query, filters = need["query"], need.get("fq", [])
        candidates = eligible(engine.docs, filters)
        eligible_ids = {engine.docs[i]["id"] for i in candidates}
        solr = {name: lexical(setups[name], query, filters, FUSION_DEPTH)["docs"]
                for name in lexical_names}
        if any(str(doc["id"]) not in eligible_ids for docs in solr.values() for doc in docs):
            raise ValueError(f"Solr returned a game outside the eligible corpus for {need['id']}")
        dense = engine.search(query, candidates, FUSION_DEPTH, single=True)
        chunked = engine.search(query, candidates, FUSION_DEPTH)
        rankings = {
            **solr,
            "dense": dense,
            "passages": chunked,
            "hybrid": fuse(solr["simple"], chunked),
            "hybrid_dense": fuse(solr["simple"], dense),
            "hybrid_boosted": fuse(solr["boosted"], chunked),
            "tuned": fuse(solr["boosted_noname"], chunked),
        }
        for name in RUNS:
            results[name].append((need, rankings[name]))

    directory = output / "runs"
    directory.mkdir(parents=True, exist_ok=True)
    for name, ranking in results.items():
        write_run(directory, name, ranking)
    manifest = {key: value for key, value in engine.manifest.items() if key != "documents"}
    manifest.update({
        "count": len(engine.docs), "depth": DEPTH, "pool_depth": POOL_DEPTH,
        "ablation_depth": ABLATION_DEPTH, "fusion_depth": FUSION_DEPTH, "rrf_k": RRF_K,
        "main_runs": list(MAIN_RUNS), "ablation_runs": list(ABLATION_RUNS),
        "lexical_setups": setups,
        "needs_sha256": hashlib.sha256(Path(NEEDS).read_bytes()).hexdigest(),
    })
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(results)} runs to {directory}")


def query(engine, method, text, filters, depth=DEPTH):
    """One query with one method (also used by the web app). The final system is
    hybrid_dense: fusion of simple Solr and the single-vector ranking."""
    candidates = eligible(engine.docs, filters)
    if method in ("simple", "boosted"):
        docs = lexical(lexical_setup(method), text, filters, depth)["docs"]
    elif method == "dense":
        docs = engine.search(text, candidates, depth, single=True)
    elif method == "passages":
        docs = engine.search(text, candidates, depth)
    elif method in ("hybrid", "tuned", "hybrid_dense"):
        source = "boosted_noname" if method == "tuned" else "simple"
        docs = fuse(lexical(lexical_setup(source), text, filters, FUSION_DEPTH)["docs"],
                    engine.search(text, candidates, FUSION_DEPTH, single=method == "hybrid_dense"))
    else:
        raise ValueError(f"Unknown method {method}")
    return docs[:depth], len(candidates)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--index", type=Path, default=INDEX)
    parser.add_argument("--output", type=Path, default=ROOT, help="Benchmark output directory")
    parser.add_argument("--device")
    parser.add_argument("--q", help="Search interactively instead of running the benchmark")
    parser.add_argument("--fq", action="append", default=[])
    parser.add_argument("--method", choices=MAIN_RUNS + ("hybrid_dense",), default="hybrid_dense")
    args = parser.parse_args()
    if not args.index.is_file():
        parser.error(f"missing {args.index}. Run make m3-index.")
    if args.q is None and args.fq:
        parser.error("--fq requires --q")
    try:
        engine = SemanticSearch(args.index, args.device, benchmark=args.q is None)
        if args.q is None:
            benchmark(engine, args.output)
            return
        docs, candidates = query(engine, args.method, args.q, args.fq)
        print(f"Corpus candidates after filters: {candidates:,}")
        print_results(f"[{args.method}] {args.q}", {"numFound": len(docs), "docs": docs})
    except requests.ConnectionError:
        parser.exit(1, "Cannot connect to Solr. Start it with make solr-start.\n")
    except (OSError, ValueError, requests.RequestException) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
