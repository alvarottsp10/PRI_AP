# Milestone 3 experiment protocol

There are two approaches for the two members. Both are compared with the original
M2 `simple` and `boosted` Solr setups, rerun on the same frozen collection.
In M2, `simple` had the higher MAP (0.634 versus 0.470), while `boosted` led on IN4.

## Approach 1 — Semantic search by passage

The index stores a passage for the title and splits each Steam description into
windows of up to 160 MiniLM tokens, with 32 tokens repeated between consecutive
windows. If a description starts with the story and only later mentions building
a base with friends, that later passage can surface the game. The game's dense
score is the highest cosine similarity of any of its passages.

| Run | What it tests |
|---|---|
| `dense` | One vector for title and description. This reproduces the original dense representation and controls for the effect of chunking. |
| `passages` | Passage vectors with maximum similarity per game. Compare against `dense` and both Solr baselines. |

## Approach 2 — Hybrid search

The `hybrid` run fuses the top 100 games from `passages` and the top 100
from `simple` with Reciprocal Rank Fusion. Each list containing the game
contributes 1/(60 + rank). Compare the hybrid with both components and
the `boosted` baseline. All runs use the original M2 queries and filters.
[MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2).
[RRF paper](https://doi.org/10.1145/1571941.1572114).

## Relevance assessment

1. Pool the top twenty from each of the main runs by information need and Steam app ID.
   The script shuffles entries within each need and omits ranks and method names.
   It carries over previously judged pairs from M2. Review those judgments if the
   underlying game details or the criteria have changed.
2. Judge outstanding pairs against the [information needs](information_needs.md).
   Use the Steam description and game modes, and check Wikipedia when the setting
   or gameplay is unclear. For IN4 verify native Linux, at least 100 reviews,
   positive ratio of at least 0.85, and horror as a primary experience.
3. Have two members independently review borderline cases. Record the game ID, the
   evidence, any disagreement and the agreed binary label. Use `1` for relevant
   and `0` for non-relevant in the `relevant` column. Leave unresolved rows blank.
4. Run `make m3-evaluate` once all rows are judged. The outputs include binary
   qrels, rank-wise R/N strings, per-need and macro-average metrics, and 11-point
   interpolated precision–recall curves through rank 20 for each need and the mean.
   The evaluator also exports the top three games and their judgments per run and need.

P@5 and P@10 show early precision. nDCG@10 rewards early relevant hits. AP@10
sums precision at relevant positions and divides by the number of relevant
games in the shared pool. MAP@10 averages AP@10 across the four needs. Recall
and the precision–recall curves are relative to the pool. Compare each setup
with the rerun baselines within M3, because M2 used a smaller pool and AP values
can change with its denominator.

## Analysis and final configuration

Use MAP@10 as the primary measure, then check nDCG@10, P@5 and the per-need
trade-offs before choosing the final configuration. Inspect whether differences
are ranking swaps or new relevant games in the top ten. For IN1 check games whose
text mentions combat, for IN2 verify online co-op and survival independently,
for IN3 distinguish setting from character or developer, and for IN4 inspect
whether the filters narrow the candidate set enough for lexical matching.
Compare scores only within a setup and use ranks for cross-method comparisons.
With four needs, the findings are descriptive and require more independently
judged queries to establish generalisation.

## Presentation

Use the [IN2 slide](../Milestones/milestone3/slide-in2.pdf) to walk through one
query from the M2 evaluation. Allow about 40 seconds.

> We wanted a survival game that friends could play together online. The simple
> setup returned ten relevant games. The boosted setup ranked a potion shop
> simulator second and a single-player game third. For the simple setup,
> precision at ten was ten out of ten. Average precision was ten out of thirteen
> because the common pool contained three more relevant games.

Then show what changes in M3 using the same need. First show the passage that
mentions online co-op, then explain how the passage ranking is fused with Solr.
Once judgments are complete, compare the single-vector and passage rankings
to explain what chunking changed. Compare the hybrid with its two inputs to
show what fusion added. Keep the slide and results available offline and
rehearse with a timer.
