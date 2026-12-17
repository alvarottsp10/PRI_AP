# PRI2026

Miguel Oliveira up202208340
Álvaro Pacheco up202207733



# GameFinder

Project developed for the Information Processing and Retrieval (PRI) course at FEUP.

## Objective

GameFinder is an information retrieval system for video game discovery. The goal is to allow users to search for games based on their characteristics and the type of experience they are looking for.

## Data Sources

| Source | Role | Access | License |
|---|---|---|---|
| [Steam Games Dataset](https://www.kaggle.com/datasets/fronkongames/steam-games-dataset) (FronkonGames) | Base collection: store descriptions, genres, tags, reviews | Download `games.json` to `data/raw/` | MIT (965 MB JSON, updated weekly) |
| [Wikidata](https://www.wikidata.org) | Link layer: Steam appid (P1733) to item, structured facts (genre, game mode, series, characters, setting) | SPARQL + `wbgetentities` API | CC0 |
| [English Wikipedia](https://en.wikipedia.org) | Long text: lead, gameplay, plot, development, reception | MediaWiki Action API | CC BY-SA 4.0 |

Raw and processed data are not versioned (see `.gitignore`).

## Pipeline

Requirements: Python 3.11+, `pip install -r requirements.txt`, Graphviz (`dot`) for the diagrams.

```
make all           # full pipeline, or step by step:
make steam         # src/process.py           games.json -> games_clean.jsonl + processing_stats.json
make wikidata      # src/collect_wikidata.py  -> data/raw/wikidata_games.jsonl
make wikipedia     # src/collect_wikipedia.py -> data/raw/wikipedia_pages.jsonl (resumable)
                   # src/process_wikipedia.py -> data/processed/wikipedia_clean.jsonl
make link          # src/link.py              -> games_linked.jsonl + link_stats.json
make characterize  # src/characterize.py      -> collection_stats.json, report/stats.tex, report/tables/
                   # src/visualize.py         -> report/figures/*.pdf
make diagrams      # report/diagrams/*.dot    -> report/figures/{pipeline_dfd,domain_model}.pdf
make report        # report/main.tex          -> report/main.pdf (or upload report/ to Overleaf)
```

Join keys: Steam `appid` = Wikidata P1733; Wikidata enwiki sitelink = Wikipedia title.

## Milestone 2: Search with Solr

Requirements: Docker Desktop running, and `data/processed/games_linked.jsonl` from the pipeline.
On Windows use `make <target> PY=python`.

```
make solr-start    # docker run --name pri_solr -p 8983:8983 solr:10  (Admin UI: http://localhost:8983)
make index         # src/solr_index.py: cores games_simple and games_english, schema + documents
make queries       # src/solr_query.py: information needs on both setups -> evaluation/runs/
make pool          # src/build_pool.py: top 10 of both setups -> evaluation/judgments.csv
                   # fill the "relevant" column (1 or 0) by hand, then:
make evaluate      # src/evaluate.py: qrels, P@10, AP, MAP, precision-recall curves
```

Ad-hoc query on one setup (for the demo):

```
python src/solr_query.py --setup solr/setup_boosted.json --q "cozy farming game"
python src/solr_query.py --setup solr/setup_boosted.json --q "horror" --fq linux:true
```

| Setup | Core | Text analysis | Query fields (eDisMax) |
|---|---|---|---|
| `simple` | `games_simple` | standard tokenizer + lowercase | `name description` |
| `boosted` | `games_english` | + ASCII folding, English stop words, Porter stemmer | `name^3 tags_text^2 genres_text description wiki_gameplay wiki_plot wiki_lead^0.5`, phrase boost `pf` |

## Project Structure

- `data/raw/` - Original datasets
- `data/processed/` - Processed datasets
- `src/` - Pipeline scripts (collection, processing, linking, characterization)
- `solr/` - Solr schemas and retrieval setups
- `evaluation/` - Information needs, runs, judgments, qrels and metrics
- `report/` - Report (ACM sigconf LaTeX), figures, generated tables and macros
## Milestone 3 — Semantic, hybrid and ablation runs

All results use the Kaggle **version 64** snapshot (154,221 raw games, 142,127 after
cleaning, 7,510 with Wikipedia). `make download` fetches the latest version and records
its version and SHA-256 in `data/raw/steam_download.json`; Kaggle only serves the latest
version, so keep a copy of `games.json` to reproduce these exact numbers.

```sh
make download && make all   # collection (data/processed/games_linked.jsonl)
make solr-start && make index
make m3-index       # MiniLM vectors: 1 per game + 1 per 160-token passage (~20 min)
make m3-runs        # 6 main runs (depth 20) + 6 ablation runs (depth 10)
make m3-pool        # blinded pool; earlier judgments are carried over
make m3-evaluate    # metrics, PR curves and report/tables/m3_*.tex
make m3-sample      # 40-pair blind sample for the agreement check
make m3-agreement   # Cohen's kappa once the judge column is filled
make app            # web interface on http://localhost:8000 (default: final system)
.venv/bin/python report/slides/build.py   # slides -> Milestones/milestone3/demo-76.pdf
.venv/bin/python report/slides/video.py   # demo video (needs ffmpeg)
```

| Run | What it is |
|---|---|
| `simple`, `boosted` | M2 Solr setups (baseline) |
| `dense` | MiniLM, one vector per game (semantic search) |
| `passages` | MiniLM, best of the title and description passages |
| `hybrid` | RRF fusion (k = 60) of `simple` and `passages` |
| `tuned` | RRF fusion of `boosted_noname` and `passages` |
| **final system** | RRF fusion of `simple` and `dense` (run `hybrid_dense`), default of the interface |
| `english_basic`, `simple_fields`, `boosted_nopf`, `boosted_noname` | lexical ablations, one change each (`solr/ablation/`) |
| `hybrid_dense`, `hybrid_boosted` | fusion ablations, one input changed |

Metrics: P@5, P@10, AP@10 = sum of P@i at relevant ranks of the top 10 divided by
min(R, 10), MAP@10, nDCG@10, 11-point PR curves. See `docs/milestone3.md` and
`evaluation/m3/judgment_notes.md`.

```sh
python src/search_m3.py --method hybrid --q "relaxing farming and decorating without battles"
python src/search_m3.py --method passages --q "psychological horror atmosphere fear" \
  --fq linux:true --fq 'positive_ratio:[0.85 TO *]' --fq 'total_reviews:[100 TO *]'
```
