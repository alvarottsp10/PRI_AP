# M3 relevance assessment

The pool contains 241 unique need/game pairs. We carried forward 69 binary
judgments from M2. The remaining 172 were assessed with assistant support
using the frozen Steam descriptions and categories, and linked Wikipedia
sections where useful. These are evidence-based judgments on the snapshot,
with no independent second assessment. The spreadsheet omits method and rank.

| Need | Judged pairs | Relevant | New pairs |
|---|---:|---:|---:|
| IN1 | 62 | 41 | 44 |
| IN2 | 69 | 45 | 51 |
| IN3 | 59 | 46 | 42 |
| IN4 | 51 | 39 | 35 |

## Decisions to check in discussion

- **IN1.** Pillow Fight (3460950), Dampf (2529290), and Cozy Cooking (4127690)
  involve fighting or defending against enemies. Cozy Time (2054740) is
  primarily an ambience and timer tool. Cozy Tent (5371810) offers activities
  such as playing chess in addition to its ambience. Combatant (3135570) is
  a calm Snake-style game despite its title. Stray optional shooting and
  archery activities in Shelter in Place (1112840) coexist with a broad set
  of other activities, and the sandbox was judged outside the focused cozy
  experience.
- **IN2.** Eden Crafters (2570210) combines resource pressure, crafting, and
  online cooperation. Penkura (739720) advertises future co-op, while the
  snapshot lists single-player. Box Zombies (2892230) and Cannibal Crossing
  (1304090) pass via Remote Play Together, consistent with M2. Survivor-like
  titles such as SwarmFall (4694100) and JUMP & MOW (4573380) were judged
  outside the requested survival/crafting loop. Project Nekrios (5408070)
  passes because barricading, salvage and expansion are part of surviving
  together. The Ultimate Multiplayer Survival Engine (5171770) identifies
  itself as a technology demo rather than a standalone game.
- **IN3.** Samurai Ninja Wars (2701840) supplies samurai combat, with
  insufficient evidence for the setting. Sairento VR (555880) is cyberpunk.
  Bushido Saga (2496720) draws on the legend of the forty-seven ronin.
  The Meiji Restoration setting of KATANA KAMI (1062340) was counted as a
  transition-era samurai setting, consistent with Fall of the Samurai
  (201271). A fictional setting can pass when the world itself is recognisably
  modelled on historical or folkloric Japan.
- **IN4.** Linux support and both review thresholds were verified in the
  frozen data for the new pairs. Anomaly monitoring in I'm on Observation Duty
  is the core of a horror experience. OneShot (420530) is predominantly a
  puzzle adventure, and Vomitoreum (1549750) was judged a horror-themed FPS
  Metroidvania. Dead End Road (448580) uses driving to deliver a horror
  experience centred on an occult pursuer.

## Sensitivity

This section refers to the first M3 pool (241 pairs, earlier AP@10 definition).
after flipping one new judgment at a time reverses the order for 16 of
172 individual flips. This tests sensitivity to label changes, rather
than estimating annotation error or statistical significance.

## Final pool on the version 64 snapshot (main runs depth 20, ablations depth 10)

The final pool has 273 need/game pairs: 236 carried over from the earlier
judgments (M2 pool and first M3 pool) and 37 new pairs, judged with the same
criteria and the same procedure. Non-relevant new pairs:

- **IN1.** Melobot - A Last Song (1937670) has guardian challenges and action
  sequences. Peaceful Gunner (1517490) is a shooter despite its title.
- **IN2.** The Last Gate (5461300) is an action roguelite; its "Survival" mode
  is waves of enemies, without crafting or base building.
- **IN3.** Second Samurai (1672360) is mostly set in prehistoric and future
  levels, the same case as First Samurai.
- **IN4.** Eversion (33680) is a platformer with a horror twist, the same case
  as CARRION and Inscryption in M2.

## Agreement check

A blind sample of 40 pairs (`agreement_sample.csv`, 20 relevant and 20 not
relevant in the pool, labels hidden) was judged independently by one author.
Agreement: 36/40, Cohen's kappa = 0.80 (`agreement.json`). The four
disagreements are borderline cases where the author was stricter than the pool:

- Base Craft: Desolate Survival (IN2): local co-op, online only via Remote Play.
- Cozy Petchi Cats (IN1): desktop pet with little gameplay.
- Mind Snares: Alice's Journey (IN4): hidden-object adventure with a horror theme.
- Death of a Wish (IN4): action game with a dark theme.

The pool labels were kept, so all runs are compared on the same judgments.

## Consistency review (after the agreement check)

The borderline decisions were reviewed against the rules applied to similar
games. Two IN4 labels changed from 1 to 0:

- Death of a Wish (2302080): a horror-themed souls-like action RPG, the same
  rule as CARRION and Vomitoreum (another main genre with a horror theme).
- Mango (1458690): a surreal puzzle adventure with "experimental horror
  elements", the same rule as OneShot and The Elision Effect.

The kappa above was measured on the labels before this review. Other
borderline groups were checked and are consistent: desktop pets are relevant
only with active play (Cozy Petchi Cats, Cozy Sanctuary 1; Cozy Cat, Tiny
Desktop Birds 0); local co-op playable online through Remote Play Together is
relevant (Base Craft, Highrisers, Box Zombies, Cannibal Crossing), LAN-only is
not (friends world, Mo Wu Tian Gong).

## Final system pooled to depth 20

The final system (fusion of simple and dense) is pooled to depth 20 like the main
runs. This added 4 pairs, all relevant under the same criteria:

- **IN2.** -HOME- Survival (1833060): survival, crafting and base building, with the
  Online Co-op category. Ruins To Fortress (2585860): survival and base building with
  PvE and the Online Co-op category, so not only competitive.
- **IN3.** Nioh 3 (3681010): set in an alternate Warring States period with yokai.
- **IN4.** Hired 2 Die (1729140): co-op survival horror; Linux, 85.1% positive, 181 reviews.
