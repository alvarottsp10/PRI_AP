# GameFinder - Information Needs

Milestone 2 list (four needs), also in `evaluation/information_needs.json`, which is the
file read by `src/solr_query.py`. The query text and filters are the same for every
retrieval setup; only the setup changes.

The retrieval unit is a **game document** (Steam text and metadata, plus the Wikipedia
sections when the game is linked). Relevance is judged against the information need,
not against the query.

## IN1 - Relaxing games without combat

**Information need:** Calm games to play when tired, where the player is never asked to fight.

**Query:** `relaxing cozy peaceful no combat`

**Relevant:** Cozy, creative, farming, puzzle or building games with no fighting.

**Not relevant:** Games that look casual or cute but are based on combat or shooting.

---

## IN2 - Cooperative survival games

**Information need:** Survival games that a group of friends can play together online.

**Query:** `co-op survival crafting base building friends`

**Relevant:** Survival or crafting games with a cooperative mode where players build and survive together.

**Not relevant:** Single-player survival games, or competitive games (battle royale, PvP only).

---

## IN3 - Games set in feudal Japan

**Information need:** Games whose story or world takes place in feudal Japan or in Japanese folklore.

**Query:** `samurai feudal japan shogun ninja`

**Relevant:** The setting is historical or mythological Japan (samurai, shoguns, ninjas, yokai).

**Not relevant:** Games developed in Japan but set elsewhere, or with only a samurai character in another setting.

---

## IN4 - Well-reviewed horror games for Linux

**Information need:** A Linux user looks for horror games that other players liked.

**Query:** `psychological horror atmosphere fear`

**Filters:** `linux:true`, `positive_ratio:[0.85 TO *]`, `total_reviews:[100 TO *]`

**Relevant:** Horror games (psychological or survival horror) that run on Linux and have mostly positive reviews.

**Not relevant:** Games that only have dark visuals or a horror tag but are another genre, such as action or puzzle.

---
