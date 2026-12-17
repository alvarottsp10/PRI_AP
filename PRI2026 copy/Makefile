# Each step only runs when its output is missing or older than its inputs,
# so "make all" after a failure resumes from the step that failed.
# Uses the project's virtual environment (.venv) when it exists, so it does not
# need to be activated first; otherwise the system python3.
# Windows: make <target> PY=python
PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

RAW       = data/raw
PROC      = data/processed
STEAM     = $(PROC)/games_clean.jsonl
WIKIDATA  = $(RAW)/wikidata_games.jsonl
WIKIPEDIA = $(PROC)/wikipedia_clean.jsonl
LINKED    = $(PROC)/games_linked.jsonl
STATS     = report/stats.tex

.PHONY: all download steam wikidata wikipedia link characterize diagrams report clean \
        solr-start solr-stop index queries pool evaluate

all: characterize

download: $(RAW)/games.json
steam: $(STEAM)
wikidata: $(WIKIDATA)
wikipedia: $(WIKIPEDIA)
link: $(LINKED)
characterize: $(STATS)

$(RAW)/games.json:
	$(PY) src/download_steam.py

$(STEAM): $(RAW)/games.json src/process.py
	$(PY) src/process.py

$(WIKIDATA): $(STEAM) src/collect_wikidata.py
	$(PY) src/collect_wikidata.py

$(WIKIPEDIA): $(WIKIDATA) src/collect_wikipedia.py src/process_wikipedia.py
	$(PY) src/collect_wikipedia.py
	$(PY) src/process_wikipedia.py

$(LINKED): $(STEAM) $(WIKIDATA) $(WIKIPEDIA) src/link.py
	$(PY) src/link.py

$(STATS): $(LINKED) src/characterize.py src/visualize.py
	$(PY) src/characterize.py
	$(PY) src/visualize.py

diagrams:
	dot -Kneato -Tpdf report/diagrams/pipeline_dfd.dot -o report/figures/pipeline_dfd.pdf
	dot -Tpdf report/diagrams/domain_model.dot -o report/figures/domain_model.pdf

report:
	cd report && tectonic main.tex

clean:
	rm -f $(PROC)/*.jsonl $(PROC)/*.json $(WIKIDATA)

# ---- Milestone 2: Solr ------------------------------------------------------
# Solr runs in Docker (container "pri_solr", http://localhost:8983).
solr-start:
	docker start pri_solr || docker run --name pri_solr -d -p 8983:8983 solr:10

solr-stop:
	docker stop pri_solr

# One core per setup: same documents, different text analysis (see solr/).
index:
	$(PY) src/solr_index.py --core games_simple --schema solr/schema_simple.json
	$(PY) src/solr_index.py --core games_english --schema solr/schema_english.json

# Run the information needs on every setup -> evaluation/runs/
queries:
	$(PY) src/solr_query.py

# Pool the top 10 of each setup -> evaluation/judgments.csv (judge by hand)
pool:
	$(PY) src/build_pool.py

# Metrics from the filled judgments -> evaluation/, report/tables, report/figures
evaluate:
	$(PY) src/evaluate.py

# ---- Milestone 3: semantic, hybrid and ablation runs ------------------------
.PHONY: m3-index m3-runs m3-pool m3-evaluate m3-sample m3-agreement app
# MiniLM vectors: one per game and one per description passage
m3-index:
	$(PY) src/semantic_index.py

# 5 main runs + 6 ablation runs -> evaluation/m3/runs/ (needs Solr and the index)
m3-runs:
	$(PY) src/search_m3.py

# Blinded pool (main runs to depth 20, ablations to depth 10) -> evaluation/m3/judgments.csv
m3-pool:
	$(PY) src/evaluate_m3.py pool

# Metrics, PR curves and report tables from the filled judgments
m3-evaluate:
	$(PY) src/evaluate_m3.py evaluate

# Blind sample for the human agreement check, then Cohen's kappa
m3-sample:
	$(PY) src/evaluate_m3.py sample

m3-agreement:
	$(PY) src/evaluate_m3.py agreement

# Web interface on http://localhost:8000
app:
	$(PY) src/app.py
