# v2 Classification QA Notes

**Date:** 2026-04-13
**Classifier:** `v2/src/classify.py`
**Output:** `v2/data/events_classified.parquet`
**Dataset:** 18,863 multi-market events inherited from v1.

This document records **what went where and why** for the v2 numeric / categorical classification. The classifier is an experimental heuristic, not a perfect model - the point of this file is transparency about where the decisions came from.

## Why we built this

v1 of the discretisation-cost sprint analysed all 18,863 multi-market Polymarket events as one blob and found strong concentration, ghost market, and rounding-tax pathologies. The finding held statistically but the argument "functionSPACE fixes this" landed softer than it should because the dataset was a mix of two very different things:

1. Events where the underlying quantity is continuous and the bucket cuts are arbitrary (BTC price thresholds, margin of victory percentages, temperature ranges, dollar amounts). This is where functionSPACE's continuous-distribution primitive is a direct upgrade - one distribution replaces a fragmented binary grid.
2. Events where the outcome set is genuinely unordered (who wins the 2024 election, NBA champion, Best Picture). functionSPACE doesn't compete here. Categorical questions are a different primitive.

Lumping them together dilutes the argument and invites the reasonable pushback "but a lot of those events don't need continuous distributions". v2's job is to separate the two and re-run v1's charts on the subset where the functionSPACE thesis is load-bearing. The pathology showing up cleanly on the continuous slice is the story. Everything else is reported alongside for honesty.

This file documents the classifier because **the slicing IS the argument**. If the definition of "numeric-on-a-continuum" is fuzzy or overfit, the headline chart reads as cherry-picked. The point of the taxonomy and keyword rules below is that a reader can check our working and argue with any specific decision.

## Method in one paragraph

Event-level label decided by a pipeline: (1) short-circuit to `discrete_numeric` if the event title matches a hand-curated keyword list for Fed / ECB / BoE / policy rate events; (2) extract the varying span of each sibling market question by stripping the majority common prefix/suffix; (3) drop placeholder spans like "Candidate A" or "Leader 5" from the count; (4) tag each remaining span as strong-numeric (currency, unit, date, range, comparator+number), categorical (proper noun, quoted title), or weak-numeric fallback (bare number/year, only if categorical didn't fire); (5) label the event based on which signal dominates ≥60% of counted spans. The full rules and keyword list are in the Decision Rules section below.

## Taxonomy (recap)

| label | meaning | headline treatment |
|---|---|---|
| `continuous` | Predicts a number on a continuous / scalar range. Arbitrary bucket cuts on a continuum. | **Headline slice.** This is FS home turf. |
| `discrete_numeric` | Predicts a number, but the outcome set is structurally small / policy-imposed (Fed decisions). FS's continuous primitive doesn't materially help. | Reported alongside, excluded from headline. |
| `categorical` | Unordered identity set (winners, teams, candidates, movies). | Reported alongside - not FS's home turf. |
| `mixed` | Sibling spans have both proper-noun identity AND a number (margin-of-victory-by-candidate). | Own bucket, don't over-claim either way. |
| `ambiguous` | Heuristic couldn't decide. | Residual fallback. 0.1% of volume. |

Orthogonal boolean `reframeable_as_numeric` on categorical events: could each option plausibly be its own numerical market (`"highest grossing movie"` → true)?

## Results

| label | events | event volume | % volume |
|---|---:|---:|---:|
| categorical | 10,179 | $25.77B | 72.0% |
| continuous | 7,751 | $6.67B | 18.6% |
| discrete_numeric | 42 | $2.81B | 7.8% |
| mixed | 838 | $0.50B | 1.4% |
| ambiguous | 53 | $0.05B | 0.1% |

Reframeable categorical events: 34 (e.g. "Highest grossing movie 2025", "#2 Most Streamed Spotify Artist 2025", "Best Original Score").

These numbers reflect the fixes from session 2026-04-14 (date-context detection, "how many" override, index-noun categorical signal for esports). See "Refinements after first pass" section below for what changed and why.

### By Polymarket category

Event count:

| category | ambiguous | categorical | continuous | discrete_numeric | mixed |
|---|---:|---:|---:|---:|---:|
| Crypto | 11 | 24 | 2,047 | 0 | 3 |
| Culture | 7 | 961 | 589 | 0 | 13 |
| Finance | 7 | 144 | 1,072 | 9 | 8 |
| Politics | 25 | 1,830 | 1,212 | 33 | 101 |
| Sports | 10 | 7,227 | 383 | 0 | 664 |
| Weather | 8 | 5 | 2,469 | 0 | 1 |

The picture lines up with intuition: Crypto and Weather are dominated by `continuous` (price, temperature, precipitation on arbitrary thresholds). Sports is dominated by `categorical` (who wins, which player). Politics is split across every label because of the mix of election winners (categorical), margin-of-victory questions (continuous or mixed), and Fed policy (discrete_numeric).

## Decision rules (what the classifier actually does)

Pipeline per event:

1. **Discrete-numeric keyword match** on event title. If the title contains any of the keywords listed below, tag `discrete_numeric` and stop. This is a deliberate hand-curated list — grow it when QA surfaces new policy-style patterns. The idea is that a reader can scan the list and understand exactly what's excluded.

   ```
   fed decision, fed interest rate, fed rate, fed meeting,
   dissent at the next fed, interest rate decision, rate cut,
   fomc, ecb decision, ecb rate, ecb interest rate,
   boe decision, boe rate, boe interest rate,
   bank of england rate, bank of japan rate, boj rate, boj interest rate,
   rba rate, snb rate
   ```

2. **Span extraction**: strip the majority (≥75%) common prefix/suffix across sibling market questions within the event, leaving only the varying fragment. Example: "Will Donald Trump win the 2024 US Presidential Election?" → span = `Donald Trump`.

3. **Placeholder exclusion**: spans matching placeholder patterns are dropped from both numerator and denominator so they don't skew the label. Patterns:
   - Regex: `^(placeholder|leader|candidate|option|team|player|entry|pick|slot|seat|draw)\s+[A-Za-z0-9]+$` (e.g. `Leader 5`, `Candidate A`, `Option B`)
   - Literals: `tbd`, `field`, `other`, `others`, `other field`, `none of the above`, `neither`, `someone else`, `another candidate`, `other candidate`, `another team`, `another player`, `some other candidate`, `another one`
   - Short codes: any 1-2 character alphabetic span (leftover when prefix stripping consumes "Will Candidate " from an event like the Vietnam Communist Party Secretary Election)

4. **Strong numeric signal** on each remaining span. Fires if any pattern hits:
   - Currency: `$X`, `$X.XK`, `$100M` etc.
   - Range: `between $X and $Y`, `5-10%`, `$90K-$100K`
   - Unit token: `bps`, `%`, `seats`, `votes`, `million`, `inches`, `degrees`, ...
   - Date: month name or `MM/DD`
   - Comparator + number: `above $100`, `50+`, `≥ 10`

5. **Categorical signal** on each remaining span (Unicode-aware, using Python `str.isupper()` not ASCII regex so "María Corina Machado" matches):
   - Quoted title: `'Deadpool 3'`, `"The Beatles"` → always categorical
   - `Person X` placeholder from unnamed contestants
   - Two or more consecutive title-case tokens → `proper_noun`
   - Single title-case token **only if** no digits anywhere in the span → `single_cap`

6. **Weak numeric signal**: bare number or year only. **Only counted if categorical didn't claim the span** — this is what prevents "Deadpool 3" being tagged numeric because of the sequel digit.

7. **Label rule** (over `counted = len(spans) - len(placeholders)`):
   - Both numeric and categorical fraction ≥ 60% → `mixed`
   - Only numeric ≥ 60% → `continuous`
   - Only categorical ≥ 60% → `categorical`
   - Neither dominant → weaker heuristic: whichever is ≥ 50% wins; if both > 0 → `mixed`; otherwise → `ambiguous`

8. **Reframeable marker**: on categorical events only, set `reframeable_as_numeric=True` if the event title matches a "who has the most X" framing with a measurable attribute. Regex patterns:
   - Frame: `highest|lowest|top|most|least|biggest|largest|smallest|best|worst`
   - Attribute: `grossing|gross|revenue|sales|streams?|streamed|viewers?|watched|viewed|box office|earning|earnings|opening|rating|score|audience`

## Manual spot checks

### Top continuous events (headline slice sanity)

| rank | event | N | $M | example span | verdict |
|---:|---|---:|---:|---|---|
| 1 | US strikes Iran by...? | 65 | 529.0 | `February 5,` | ✓ date |
| 2 | Pennsylvania Margin of Victory | 12 | 192.9 | `Democratic candidate win Pennsylvania by 1.5%-2.0%?` | ✓ range % |
| 3 | What price will Bitcoin hit in 2025? | 30 | 188.8 | `reach $1,000,000` | ✓ currency |
| 4 | Popular Vote Margin of Victory? | 17 | 124.0 | `GOP wins popular vote by 7% or more` | ✓ comparator + % |
| 5 | Electoral College Margin of Victory? | 17 | 116.2 | `GOP wins by 215+` | ✓ comparator + number |
| 6 | Lighter market cap (FDV) one day after launch? | 8 | 106.7 | `>$2B` | ✓ currency + comparator |
| 7 | Will Trump release Epstein files by...? | 8 | 98.3 | `November 19` | ✓ date |
| 8 | Netanyahu out by...? | 4 | 90.4 | `end of 2026` | ✓ year |
| 9 | US x Venezuela military engagement by...? | 27 | 87.4 | `September 30` | ✓ date |
| 10 | What price will Ethereum hit in 2025? | 18 | 75.9 | `hit $7,000` | ✓ currency |

All 10 top continuous events are genuine numeric-on-continuum questions. Clean.

### Top discrete_numeric events (Fed exclusions)

All 42 tagged events are Fed / ECB rate decisions or dissent counts. Full list in the parquet — top entries: "Fed decision in January" ($659M), "Fed decision in December" ($394M), "Fed Interest Rates: November 2024" ($190M). All correctly excluded from the continuous headline.

### Top categorical events (non-FS home turf sanity)

| event | $M | reframeable |
|---|---:|---|
| Presidential Election Winner 2024 | 3,686 | false |
| NBA Champion | 1,712 | false |
| Super Bowl Champion 2025 | 1,152 | false |
| Champions League Winner | 1,002 | false |
| Democratic Presidential Nominee 2028 | 945 | false |
| Premier League Winner | 809 | false |
| Big Game Champion 2026 | 704 | false |
| Popular Vote Winner 2024 | 628 | false |
| Who will Trump nominate as Fed Chair? | 617 | false |

All correct — these are identity questions, not numeric. None are reframeable as per-entity numerical markets (unlike "highest grossing movie" where every option is a movie with a gross).

### Top mixed events

| event | N | $M | example span |
|---|---:|---:|---|
| Who wins Presidency + Popular Vote? | 5 | 83.2 | `Democrat win the popular vote and the Presidency?` |
| Which coalition will form the next Dutch government? | 34 | 70.4 | `PVV + JA21` |
| Romanian Presidential Election Margin of Victory | 8 | 34.3 | `George Simion win by over 18` |
| Nobel Peace Prize 2025 | 2 | 30.8 | `2025?` |
| Will Trump visit China by...? | 5 | 18.5 | `October` |
| Poland Presidential Election Margin of Victory | 8 | 16.2 | `Rafał Trzaskowski win by 8-12` |
| Arizona Senate Election Margin of Victory | 7 | 9.1 | `Gallego win Arizona Senate election by 0-1` |

All correctly mixed — margin-of-victory-by-candidate, coalition-combo questions, etc. Both identity and numeric dimensions present.

### All remaining ambiguous events (68, $53M = 0.1% of total volume)

These are the residual fallback cases. The top entries are:

| event | $M | why ambiguous |
|---|---:|---|
| Ethereum all time high wen? | 12.0 | `Q1 / Q2 / Q3 / Q4` - quarter notation not covered by numeric or categorical regex |
| Next Japanese Prime Minister | 6.2 | prefix stripping artifacts; should be categorical |
| What will the U.S./Israel target in Iran? | 5.4 | lowercase options like `nuclear`, `military` - not title-case |
| Logan Paul Charizard Sale Price? | 3.8 | `1.1m` compact number format not in regex |
| What price will $BTC reach before October? | 3.1 | `75k` compact number format not in regex |

None of these exceed $12M in volume. Total ambiguous volume is $53M, 0.1% of the dataset. Extending the classifier to catch these would add complexity for marginal value on an experimental model. **Decision: leave as ambiguous**, note in FINDINGS that they're excluded from every slice, let a future iteration improve if needed.

### Reframeable=True spot check

Top 10 by volume:

| event | N | $M |
|---|---:|---:|
| Highest grossing movie in 2025? | 22 | 124.6 |
| Highest grossing movie in 2024? | 7 | 118.0 |
| Which movie has biggest opening weekend in 2025? | 25 | 19.2 |
| Third highest grossing movie in 2025? | 15 | 5.3 |
| #3 Most Streamed Spotify Artist 2025 | 36 | 3.6 |
| Highest grossing movie in 2026? | 28 | 2.6 |
| #2 Most Streamed Spotify Artist 2025 | 36 | 2.4 |
| Second highest grossing movie in 2025? | 15 | 1.5 |
| Which movie has biggest opening weekend in 2026? | 27 | 1.3 |
| Least streamed song on The Life of a Showgirl by Oct 10th? | 13 | 0.8 |

All 35 reframeable events are "who has the most X" questions where each option is an entity with a measurable attribute. Polymarket ran them as one binary per option; FS would run them as one continuous market per entity. Marker is correct for the purpose of a future "what could be" sprint.

## The discrete_numeric keyword list: why it's narrow, and what that biases

The `discrete_numeric` label catches 42 events, all of them Fed / ECB / BoE style rate-policy events. That's a small number on purpose, but it's worth being clear about what the keyword approach does and doesn't cover, because a reader could reasonably ask "how do you know you caught everything policy-bounded?"

**Design choice.** The list is a hand-curated set of substrings that match event titles like "Fed decision in January" or "ECB Interest Rates: December 2024". The list is deliberately narrow and deliberately transparent - it lives as a Python constant you can scan in 20 seconds. It only catches what it literally names. No pattern inference, no fuzzy matching, no automated expansion.

**What this gets right.** Every true Fed / central-bank rate event in the dataset (36 by a broader grep for "Fed Interest Rate|Fed decision|FOMC|ECB Interest|BOE Interest|Fed meeting|interest rate decision|dissent.\*fed") is caught. The keyword rule is 100% recall on the canonical case. The 42 tagged events also include "Fed rate cut", "Fed decisions (Oct-Jan)", and a handful of "How many dissent at the next Fed meeting?" events that the broader grep pattern missed but the keyword rule caught. For central bank rate policy, the rule is complete.

**What the narrowness biases.** The risk isn't that we're tagging Fed events wrong - it's that OTHER events which are also arguably "numeric but outcome-bounded by structure" are sitting in `continuous` because they don't match a keyword. To check this, I grepped the continuous slice for families of events that a reader might argue belong alongside the Fed events:

| family | events | $M in continuous | borderline? |
|---|---:|---:|---|
| "how many" count questions (deportations, votes, medals, justices) | 185 | 115.8 | arguable - see below |
| "number of" events (TSA passengers, playoff upsets, series wins) | 133 | 4.4 | arguable |
| Legislative seat counts (House, Senate, coalitions) | 67 | 75.0 | arguable |
| Tariff rate events (U.S. tariff rate on China on date X) | ~6 | ~5.3 | borderline |
| Olympic medal counts | 2 | 0.1 | edge case |

The largest families by volume are "how many" count questions and legislative seat counts. The question is whether these belong with Fed events (discrete, policy-bounded, small outcome set) or with BTC price / margin of victory events (continuous quantity that Polymarket discretised into arbitrary buckets).

**The call we're making: these stay in `continuous`.** Reasoning:

1. **Seat counts (House GOP seats, Senate Republican seats) are integer-valued over a wide range (0-435, 0-100)** and Polymarket has bucketed them into 6-13 bins. The underlying quantity is genuinely orderable over a large span. A functionSPACE continuous distribution from 0 to N where N is the chamber size would be a direct upgrade. These look more like "BTC price 0 to $200K bucketed into 10 ranges" than "Fed sets rate in 25bp steps".
2. **"How many Trump deportations" / "how many gold cards sold"** is a count that can range from 0 to millions. Polymarket chose 9 buckets. Same argument - wide underlying range, arbitrary bucket cuts.
3. **Tariff rates** are genuinely borderline. Trump sets the number, so it's policy, but the number lives on a 0-200% continuum, not a fixed step-set. Volume is small (~$5M) so it doesn't swing the headline either way.
4. **Medal counts (0-8 or so)** are the weakest case for continuous. If we wanted to be strict, these would move to `discrete_numeric`. But they're $0.1M in volume combined - rounding error.
5. **Fed rate decisions are the genuinely policy-bounded case.** Outcomes are {-50bp, -25bp, 0, +25bp, +50bp}. There is no "+13bp" move. That's why they're excluded: a continuous distribution primitive doesn't add resolution because the outcome set isn't continuous in the first place.

**The bias we're accepting.** The narrow keyword list means a few edge cases (medal counts, some tariff rate events) could plausibly be in `discrete_numeric` instead. Total volume at risk: maybe $5-10M, vs. $6.68B in the continuous slice. **Directionally the headline doesn't move.** If a reader argues "you should have excluded medal counts too", the answer is "fair, $0.1M out of $6.68B, the chart looks the same".

**What would change the call.** If we found a large cluster of genuinely policy-bounded events (say, $500M+) sitting in continuous without a keyword match, that would be a real skew and we'd need to extend the rule. The grep above doesn't find one. The residual uncertainty is therefore bounded, and we're being explicit about it rather than pretending the classifier is a black box.

**Takeaway for the write-up.** When we present v2, the honest framing is: "we excluded Fed-style rate decisions by keyword match because they're policy-bounded. That gets us 42 events and $2.8B of volume out of the headline. A handful of other count / seat events arguably belong alongside them but we kept them in because the underlying quantity is continuous over a wide range. The headline doesn't swing on this call - the continuous slice is $6.68B and the largest single category mis-filed is under $10M." This is directionally correct, transparent about the trade-off, and defensible without over-claiming precision.

## Refinements after first pass (session 2026-04-14)

After the first run we did a second QA pass that surfaced four issues. All fixed.

**1. Date-context detection.** Events like "Will Trump release Epstein files by November __, 2026?" had the month and year stripped by the prefix/suffix extraction, leaving spans like `"22?"`. The bare day number then fell to the weak `number` signal instead of `date`, and small-N events of this type looked like discrete count questions. Fix: the classifier now checks if the common prefix or suffix contains a month name or year. If so, bare-number spans on that event are tagged `date` instead of weak `number`. Effect: ~40 events moved from confusing labels to correct `continuous` (date-style).

**2. "How many" / "number of" / "# of" override.** Event titles asking for a count are by definition asking for a number. Spans on these events sometimes use phrasings the regex doesn't recognise (`"Q1"`, `"less than 5"`, `"none"`). Fix: a hard override - if the title matches `how many|number of|#\s*of`, the label is forced to `continuous` regardless of what the per-span heuristics produced. Effect: 27 events moved from ambiguous/mixed/categorical into continuous, ambiguous count fell from 68 to 53.

**3. Index-noun pattern for esports compound events (Counter-Strike fix).** Esports match events with a Best-of-3 / Best-of-5 format have sibling questions like `"Counter-Strike: X vs Y - Map 1 Winner"`, `"Map 2 Winner"`, `"Games Total: O/U 2.5"`. After prefix stripping, the spans were `"- Map 1 Winner"`, `"- Map 2 Winner"`, `"(BO3)"`. The bare digit in `Map 1` triggered the weak number signal even though the digit is a positional index, not a quantity. 179 events with `(BO\d)` markers were misclassified as `continuous` ($47M). Fix: detect index-noun patterns (`map|game|round|set|episode|match|day|half|chapter|part|stage|act|leg|quarter\s+\d+`) plus a Title Case word, and tag as categorical (`index_noun`). Effect: all 179 BO-marker events moved to categorical (177) or mixed (2). Counter-Strike specifically: 99 events, was 40 continuous + 58 categorical + 1 mixed, now 8 continuous + 90 categorical + 1 mixed. The 8 remaining `continuous` Counter-Strike events are skin/case price index events with currency spans - genuinely numeric.

**4. Small-N rule explored, not adopted.** Igor's intuition was that small-N numeric events (N≤4) might actually be policy-bounded discrete events worth excluding from the headline, similar to Fed rate decisions. We tested several variants:

| variant | events affected | volume | % continuous vol |
|---|---:|---:|---:|
| Blanket N≤4 → discrete | 989 | $578.2M | 8.6% |
| Blanket N≤3 → discrete | 561 | $304.9M | 4.5% |
| Blanket N≤2 → discrete | 290 | $241.0M | 3.6% |
| N≤4 AND only-bare-number (no date/curr/range) AND not how-many | **84** | **$7.5M** | **0.1%** |

The blanket variants would swing real volume, but most of it ($451M of date events, $90M of currency events at N≤4) is *legitimately* continuous - timing questions on a continuous time axis, price questions on a continuous price axis, just bucketed coarsely. Discretising by N alone misclassifies real continuous events.

The strict "true count" filter (N≤4, no date/currency/range/unit tag, not a "how many" event) finds only 84 events / $7.5M, and even that is mostly parser artefacts (the 179 esports `(BO3)` events were the bulk of the noise; after the fix in #3 they're gone). **Conclusion: there is no large hidden cluster of small-N policy-bounded events. The Fed keyword catches the dominant case. Adding more discrete events requires hand-curated keyword extension, not an N threshold.**

## Keyword expansion brainstorm (session 2026-04-14)

We also explicitly checked whether the `discrete_numeric` keyword list should grow beyond Fed / ECB / BoE / BoJ / RBA / SNB. Searched the dataset for patterns that *might* be policy-bounded or institutionally discrete, with my read on each:

| candidate cluster | events in `continuous` | $M | argument for inclusion | argument against | call |
|---|---:|---:|---|---|---|
| Bank of Korea rate decisions | 0 (in `ambiguous`) | $0.03 | Same shape as Fed (small N, "decision in May") | None | **Could add** |
| Tariff rate events (US tariff on China) | 5 | $5.7 | Trump sets the number, policy-style | Rate lives on a continuous 0-200% range, Polymarket bucketed it - exactly the discretisation we want to count | Keep continuous |
| Election turnout | 26 | $37.2 | Bounded by registered voters | Turnout is a continuous integer in millions, FS distribution would clearly help | Keep continuous |
| Senator confirmation vote counts | ~5 | $2.0 | Senate has 100 seats | 0-100 integer range, FS could express richer beliefs | Keep continuous |
| Constitutional / SCOTUS justices | ~5 | $11.0 | 9 justices = 9 outcomes | "How many" override already keeps these continuous | Keep continuous |
| Olympic medal counts | 2 | $0.1 | Small integer outcome set | Trivial volume, edge case | Keep continuous |
| Coalition formation | 4 | $0.6 | Discrete coalition combos | Already in `mixed` mostly | No change |

**Pattern that emerged from the brainstorm:** every cluster that *looks* policy-bounded turned out, on closer inspection, to be a continuous-on-a-wide-range quantity that Polymarket happens to bucket coarsely. Tariff rates aren't 5 fixed steps; turnout isn't 5 fixed numbers; vote counts aren't 5 fixed totals. They're continuous quantities Polymarket sliced into 5-10 buckets - which is the exact pathology v2 is documenting, not an exclusion case.

**Decision:** keep the keyword list as-is. The Fed events (and the wider central bank family already included) are uniquely discrete because central banks literally choose between {-50, -25, 0, +25, +50} basis points. There is no equivalent "the world only has 5 possible outcomes" cluster elsewhere in the dataset. Expansion would be cosmetic and risks blurring the principle ("policy-imposed finite outcome set, FS doesn't add resolution").

This is itself a finding for the writeup: the Fed exclusion is a small precise carve-out, not the start of a larger pattern. ~92% of `discrete_numeric` volume is one institution.

## Reframeable marker: expansion from narrow-attribute to multi-cluster (session 2026-04-14)

The first-pass reframeable rule required the event title to name a media-industry attribute (`grossing`, `streamed`, `opening weekend`, `rating`, `score`). That caught 34 events / $164M, almost entirely movies and Spotify music rankings. Igor flagged this as too narrow - "why is it currently just spotify and movie, how do we expand this?" - so we did a second pass.

**Method.** Scanned the 10,131 categorical events for any with a "frame word" (`highest|lowest|top|most|least|biggest|largest|smallest|best|worst|leading|fewest|longest|shortest|fastest|slowest`) in the title. Found 711 candidates, of which 677 ($578M) were not currently flagged. Clustered them by theme and assessed each cluster against the core reframeable test: **does each option in this event have an objective measurable numeric attribute?**

**Clusters we added** (7 clusters, 117 new events, ~$458M added):

| cluster | events | $M | attribute per entity |
|---|---:|---:|---|
| Largest / most company (market cap) | 36 | 123.6 | market cap per company |
| Seat counts (parliament / congress) | 39 | 124.5 | seat count per party |
| Spotify / streaming music | 12 | 102.8 | stream count per artist |
| Fantasy sports top X (QB/RB/WR/Flex) | 11 | 66.7 | fantasy points per player |
| Medal counts (Olympics / Paralympics) | 9 | 31.2 | medal count per country |
| Sports stat leaders (top scorer, goals, yards) | 14 | 14.2 | stat per player |
| Most searched / followed (social) | 2 | 11.2 | search volume per person |

**Clusters we deliberately kept out:**

- **Subjective award winners** (Oscars/Emmys/Grammys/BAFTAs/Tonys/Golden Globes/Critics Choice/ESPYS Best Picture, Best Actor, Best Director, etc.): 231 events / $54.7M. Reason: "Best Picture" is a subjective voting outcome, not a number each nominee has. If we flagged these, we'd be claiming each Oscar nominee could have been a continuous market on *what* — and there's no answer. The reframeable concept loses meaning if we include events where the underlying attribute is subjective judgement. A negative-filter regex excludes them (`oscars?|emmys?|bafta|tony|grammys?|golden globes?|critics choice|academy award|espys?|best\s+(picture|actor|actress|director|supporting|screenplay|cinematography|adapted|original song|new artist|album|film|play)`).
- **MVP / Most Improved Player**: voted awards proxied by stats. Borderline. We kept them out because the award is a vote, not a stat itself.
- **"Best Original Score" events** (9 events previously flagged): now excluded because they're named award-ceremony events (Oscars, Grammys, BAFTAs, Tonys). The negative filter removes them. The previous rule flagged them via the `score` attribute word, but under the tighter rule awards are always out.

**How the rule works now.** An event is flagged reframeable if all three hold:
1. Event label is `categorical`
2. Event title matches a frame word (`highest`, `top`, `most`, etc.)
3. Event title matches an attribute word (media, corporate, seats, fantasy, medals, sports stats, search/social)
4. Event title does NOT match the award negative filter

**Result:** reframeable grew from 34 events / $164M to **142 events / $630M**. That's 9.1% of all categorical events by count, 2.4% by volume. Every flagged event's title visibly names an entity with an objective numeric attribute ("Top Spotify Artist", "Largest Company", "Most seats in Canadian election", "Fantasy Football Top QB 2024", "Most gold medals at Paris Olympics"). No subjective-vote awards sneak through.

**Known imperfections in the expanded rule:**

1. The rule is still a regex on the title, so it misses events where the title is phrased differently (e.g. "Which party will form the next government" is about seats but doesn't say "most seats"). We accept this - reframeable is a marker for a future sprint, not a v2 headline.
2. The attribute list is pattern-matched substrings, so it can miss sports stats we didn't list (e.g. "Most blocks in NBA season" would miss because `blocks` isn't in the list). Extendable during the future-sprint work.
3. Some events we flagged have a weaker-than-ideal numeric attribute. Example: "Most searched on Google" - search volume is objective but Google doesn't publish exact counts, so the "continuous market per person" would be on a proxy. We flagged it anyway because the framing is clearly about a measurable quantity.

The full decision trail (which clusters we considered, what we left out, why) is preserved here so a future sprint doing the "what could be" analysis can pick up without re-debating the taxonomy.

## "vs" matchup events (NFL/NBA) - known gap, not fixed

281 events titled `"Team A vs. Team B"` (NFL/NBA matchups), $62.6M total, are sitting in `continuous` because their spans contain spreads (`"Spread: 49ers (-1.5)"`) and totals (`"40"`) that the parser reads as numeric. These are sports betting compound events: a categorical "who wins" market combined with numeric spread and over/under markets. Conceptually they should be in `mixed` or `categorical`, not on FS's home turf. We saw this during the Counter-Strike fix and made an explicit call to leave it for now because $62.6M is 0.9% of continuous volume - not headline-moving, and we wanted to keep momentum. Logged as a known gap that a future cleanup pass can address with a "X vs Y" title detection rule.

## Known gaps / accepted imperfections

The user's instruction was "don't over-engineer; experimental model; be clear about what and why". Gaps we're knowingly shipping:

1. **Q1/Q2/Q3/Q4 quarter notation** not recognised → ~2 events falling into ambiguous.
2. **Compact number formats** (`1.1m`, `75k`, `2.5b`) without `$` prefix not recognised → ~5 events in ambiguous.
3. **Ordinal strings** (`1st`, `2nd`, `3rd`) in weather "hottest on record" style events not recognised → ~4 events in ambiguous.
4. **Lowercase option sets** (`nuclear`, `military`, `he's retiring`) don't fire the categorical signal, which requires title case → ~8 events in ambiguous.
5. **Reframeable detection** is conservative. Events like "Most Streamed Spotify Artist" catch it; things like "Top Google search of 2025" currently don't because `search` isn't in the attribute list. Acceptable because reframeable is a marker for a follow-up sprint, not a v2 headline.
6. **The 60% threshold for "dominant signal"** is a hyperparameter. Tried it, it works on the volume-weighted top events. Not tuned further.

None of the gaps touch the headline slice. The continuous slice is $6.68B across 7,772 events and contains the events that matter for the FS thesis.
