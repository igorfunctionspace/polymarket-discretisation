"""Data fetching for discretisation cost analysis.

Fetches event and market metadata from the Polymarket Gamma API.
No trade-level data (Goldsky) is needed for v1 — all metrics derive from
event/market metadata (volume, liquidity, prices, structure).

Strategy: Fetch per-category via tag_id to avoid the micro-trading event flood
(200K+ "Up or Down" 5-minute events that dominate unfiltered pagination).
Then do one untagged sweep with micro filter for events not in any category.

Each market row is tagged with event-level metadata for downstream slicing:
  - event_id, event_title, category, created_at, closed, neg_risk, event_volume
  - num_markets: count of markets in the parent event
  - market_id, question, volume, liquidity_clob, outcome_prices, clob_token_ids
"""

import json
import time
from pathlib import Path

import pandas as pd
import requests

from .config import GAMMA_API, CATEGORIES, DATA_DIR


# Micro-trading event patterns to exclude from untagged sweep
MICRO_EVENT_PATTERNS = ["Up or Down", "In-Game Trading"]


def _is_micro_event(title: str) -> bool:
    """Check if an event title matches a micro-trading pattern."""
    for pattern in MICRO_EVENT_PATTERNS:
        if pattern.lower() in title.lower():
            return True
    return False


def _parse_category(event: dict) -> str:
    """Extract primary category from event tags."""
    known = {
        "Politics", "Crypto", "Sports", "Finance", "Culture",
        "Science", "Tech", "Entertainment", "World", "Business",
    }
    tags = event.get("tags", [])
    if not isinstance(tags, list):
        return "Other"
    for t in tags:
        label = t.get("label", "") if isinstance(t, dict) else ""
        if label in known:
            return label
    return "Other"


def _parse_outcome_prices(raw) -> list[float] | None:
    """Parse outcomePrices field, handling both string and list formats."""
    if raw is None:
        return None
    if isinstance(raw, str):
        try:
            prices = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None
    else:
        prices = raw
    if not isinstance(prices, list) or len(prices) == 0:
        return None
    try:
        return [float(p) for p in prices]
    except (ValueError, TypeError):
        return None


def _parse_clob_token_ids(raw) -> list[str]:
    """Parse clobTokenIds field, handling both string and list formats."""
    if raw is None:
        return []
    if isinstance(raw, str):
        try:
            ids = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return []
    else:
        ids = raw
    if not isinstance(ids, list):
        return []
    return [str(i) for i in ids]


def _event_to_rows(event: dict, category_override: str | None = None) -> list[dict]:
    """Convert one API event into one or more market rows."""
    markets = event.get("markets", [])
    num_markets = len(markets)
    if num_markets == 0:
        return []

    event_id = str(event.get("id", ""))
    event_title = event.get("title", "")
    category = category_override or _parse_category(event)
    created_at = event.get("createdAt", "")
    closed = bool(event.get("closed", False))
    neg_risk = bool(event.get("negRisk", False))
    event_volume = float(event.get("volume", 0))

    rows = []
    for m in markets:
        prices = _parse_outcome_prices(m.get("outcomePrices"))
        rows.append({
            "event_id": event_id,
            "event_title": event_title,
            "category": category,
            "created_at": created_at,
            "closed": closed,
            "neg_risk": neg_risk,
            "event_volume": event_volume,
            "num_markets": num_markets,
            "market_id": str(m.get("id", "")),
            "question": m.get("question", ""),
            "market_volume": float(m.get("volume", 0)),
            "liquidity_clob": float(m.get("liquidityClob", 0) or 0),
            "yes_price": prices[0] if prices and len(prices) > 0 else None,
            "no_price": prices[1] if prices and len(prices) > 1 else None,
            "clob_token_ids": _parse_clob_token_ids(m.get("clobTokenIds")),
        })
    return rows


def _fetch_category(tag_id: int, category_name: str, max_offset: int = 20000) -> list[dict]:
    """Fetch all events for a single category via tag_id."""
    rows = []
    offset = 0
    event_count = 0
    micro_skipped = 0

    while offset < max_offset:
        try:
            resp = requests.get(
                f"{GAMMA_API}/events",
                params={"limit": 100, "offset": offset, "tag_id": tag_id},
                timeout=30,
            )
            resp.raise_for_status()
            events = resp.json()
        except Exception as e:
            print(f"    Error at offset {offset}: {e}")
            time.sleep(2)
            try:
                resp = requests.get(
                    f"{GAMMA_API}/events",
                    params={"limit": 100, "offset": offset, "tag_id": tag_id},
                    timeout=30,
                )
                resp.raise_for_status()
                events = resp.json()
            except Exception as e2:
                print(f"    Retry failed: {e2}. Stopping.")
                break

        if not events:
            break

        for event in events:
            if _is_micro_event(event.get("title", "")):
                micro_skipped += 1
                continue
            event_count += 1
            rows.extend(_event_to_rows(event, category_override=category_name))

        offset += 100
        if len(events) < 100:
            break
        time.sleep(0.15)

    print(f"  {category_name}: {event_count:,} events, {len(rows):,} market rows"
          f"{f' ({micro_skipped:,} micro skipped)' if micro_skipped else ''}")
    return rows


def discover_all_events(
    max_offset_per_category: int = 20000,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Fetch metadata for all Polymarket events, category by category.

    Fetches each known category via tag_id (avoids the micro-trading event
    flood that dominates unfiltered pagination). Deduplicates events that
    appear in multiple categories.

    Cache: data/events_metadata.parquet
    Summary: data/events_summary.json

    Args:
        max_offset_per_category: Safety limit per category (default 20K).
        force_refresh: If True, re-fetch even if cache exists.

    Returns:
        DataFrame with one row per market (event columns repeated).
    """
    cache_path = DATA_DIR / "events_metadata.parquet"
    summary_path = DATA_DIR / "events_summary.json"

    if cache_path.exists() and not force_refresh:
        print(f"Loading cached metadata from {cache_path.name}")
        df = pd.read_parquet(str(cache_path))
        print(f"Loaded {len(df):,} markets across {df['event_id'].nunique():,} events")
        return df

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    all_rows = []
    seen_event_ids = set()
    category_stats = {}

    print("Fetching events by category from Gamma API...\n")

    # Fetch each known category
    for cat_name, tag_id in CATEGORIES.items():
        rows = _fetch_category(tag_id, cat_name, max_offset_per_category)
        # Deduplicate: events can appear in multiple categories
        new_rows = []
        for r in rows:
            eid = r["event_id"]
            if eid not in seen_event_ids:
                new_rows.append(r)
            # Track event ID at first market row
            seen_event_ids.add(eid)
        # Only add rows for events we haven't seen before
        # But we need all market rows for events we keep
        event_ids_in_batch = {r["event_id"] for r in rows}
        new_event_ids = event_ids_in_batch - (seen_event_ids - event_ids_in_batch)
        # Simpler: just deduplicate by market_id at the end
        all_rows.extend(rows)
        category_stats[cat_name] = {
            "events": len(event_ids_in_batch),
            "market_rows": len(rows),
        }

    # NOTE: Untagged sweep removed — the default /events endpoint is dominated
    # by 200K+ micro-trading events that make pagination impractical.
    # The 5 known categories cover all events relevant to this analysis.
    # Events in minor categories (Science, Tech, World, Business, Entertainment)
    # will appear if they share a tag with a known category, but pure-untagged
    # events are excluded. This is a known limitation.

    # Build dataframe and deduplicate by market_id
    df = pd.DataFrame(all_rows)
    if len(df) > 0:
        before = len(df)
        df = df.drop_duplicates(subset=["market_id"], keep="first")
        dupes = before - len(df)
        if dupes > 0:
            print(f"\n  Deduplicated {dupes:,} duplicate market rows (cross-category overlap)")

    # Parse created_at to datetime
    if len(df) > 0 and "created_at" in df.columns:
        df["created_at"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)

    # Cache
    if len(df) > 0:
        df.to_parquet(str(cache_path), index=False)
        print(f"\nCached {len(df):,} market rows to {cache_path.name}")

    events_df = df.groupby("event_id").first() if len(df) > 0 else pd.DataFrame()
    single = (events_df["num_markets"] == 1).sum() if len(events_df) > 0 else 0
    multi = (events_df["num_markets"] >= 2).sum() if len(events_df) > 0 else 0

    summary = {
        "total_events": len(events_df),
        "single_market_events": int(single),
        "multi_market_events": int(multi),
        "total_market_rows": len(df),
        "fetch_date": pd.Timestamp.now(tz="UTC").isoformat(),
        "strategy": "per-category via tag_id (Politics, Crypto, Sports, Finance, Culture)",
        "micro_patterns_excluded": MICRO_EVENT_PATTERNS,
        "category_stats": category_stats,
    }
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2)

    print(f"\nDone: {len(events_df):,} events")
    print(f"  Single-market: {single:,}")
    print(f"  Multi-market:  {multi:,}")
    print(f"  Market rows:   {len(df):,}")

    return df
