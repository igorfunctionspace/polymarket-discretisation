# Future Work (from v2)

## 1. Reframeable-as-numeric analysis (the "what could be")

**Idea origin:** Igor's clarification during v2 scoping on 2026-04-13. Some categorical events could plausibly have been run as numerical markets per entity, with strictly more informational value:

- "Highest grossing movie in 2024?" → 7 binary markets, one per movie, each asking "Will X be the highest?". Instead: one continuous market per movie asking "What will X gross?". Seven continuous distributions aggregate into a probability-weighted ranking that's strictly richer than the binary question.
- "Most Streamed Spotify Artist 2025" → same pattern, 36 options.
- "Which movie has biggest opening weekend" → same.

v2 ships a `reframeable_as_numeric` bool on categorical events so a follow-up sprint can count, volume-weight, and analyse these without re-tagging. 142 events flagged after expansion on 2026-04-14 across 7 clusters: largest company (market cap), seat counts (parliament), Spotify rankings (stream count), fantasy sports (fantasy points), medal counts (Olympic), sports stat leaders (goals/yards/etc), most searched (search volume). Total $630M in flagged categorical volume. See `classification-qa.md` for the cluster breakdown and the decision not to include subjective award votes.

**Key question for a follow-up:** how much volume sits in reframeable categorical events, and what's the lift from reframing (more information per event, better-defined tails, no ghost markets because every entity has a single continuous distribution)?

**Analytical angle:** compare the information content of a categorical "who has most X" market (a multinomial with N outcomes) vs a collection of N continuous markets (N probability distributions). Under the same capital, how much more belief-shape can traders express?

**Technical prerequisites:**
- Extend the reframeable heuristic. Current regex only catches `highest|lowest|top|most|least|biggest|largest|smallest|best|worst` combined with specific attribute words (`grossing|revenue|sales|streams|viewers|...`). Would need expansion to catch "Top Google search", "Best Picture winner" (arguably not reframeable - movies don't have a "best-picture-ness" number), etc.
- Manual review of each flagged event to confirm the reframed version is actually implementable. Some are obvious (gross per movie); others are fuzzier (streams is a count per song but timing matters).

**Not started.** Log only.

## 2. Classifier refinements not worth doing for v2

Accepted as known gaps (see `classification-qa.md` "Known gaps"):

- Quarter notation (`Q1`, `Q2`) as numeric
- Compact number formats (`1.1m`, `75k`, `2.5b`) without `$` prefix
- Ordinal strings (`1st`, `2nd`, `3rd`) for "hottest on record" events
- Lowercase option sets (`nuclear`, `military`, `he's retiring`)

Total affected: ~20 events, ~$53M volume, 0.1% of dataset. Not worth extending the classifier for an experimental model.

## 3. Extend discrete_numeric keyword list

Currently catches 42 Fed / ECB / BoE / BoJ / RBA / SNB rate events. If the dataset grows or a future sprint adds more central bank coverage (PBoC, RBI, etc.), extend `DISCRETE_NUMERIC_KEYWORDS` in `v2/src/classify.py`. Keep it as an explicit human-readable list - do not replace with pattern inference.

## 4. Trade-level validation

v1 and v2 both use point-in-time Gamma metadata (cumulative lifetime volume, one liquidity snapshot). A full-fidelity analysis of "when do tail markets die" and "how does liquidity re-concentrate over an event's lifetime" needs trade-level data (Goldsky or CLOB historical fills). Deferred from v1, still deferred here.
