"""Shared configuration for discretisation cost analysis."""

from pathlib import Path

# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------

GAMMA_API = "https://gamma-api.polymarket.com"

# ---------------------------------------------------------------------------
# Polymarket category tag IDs (discovered from /tags and /events endpoints)
# ---------------------------------------------------------------------------

CATEGORIES = {
    "Politics": 2,
    "Crypto": 21,
    "Sports": 1,
    "Finance": 120,
    "Culture": 596,
    "Weather": 84,
}

# Reverse lookup: tag_id -> category name
TAG_TO_CATEGORY = {v: k for k, v in CATEGORIES.items()}

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "output"
