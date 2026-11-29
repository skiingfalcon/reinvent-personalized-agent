"""Search service — POST /search (natural language property search)."""
import re

from config import get_state
from partners import invoke_tool
from services.state import attach_joined


def handle_search(body: dict, session_id: str) -> dict:
    """Interactive property search. Parses query for bedrooms, price, area."""
    query = body.get("query", "").lower()
    no_budget_cap = body.get("no_budget_cap", False)
    state = get_state(session_id)

    if no_budget_cap:
        max_price = 999999999
    else:
        if state.get("affordability"):
            max_price = state["affordability"]["max_property"]
        else:
            profile = state.get("profile", {})
            max_price = profile.get("max_budget", 320000) or 320000

    bed_match = re.search(r"(\d+)\s*bed", query)
    min_beds = int(bed_match.group(1)) if bed_match else 0

    price_match = re.search(r"(?:under|below|max|<)\s*[£$]?(\d+)\s*k?", query)
    if price_match:
        price_val = int(price_match.group(1))
        max_price = price_val * 1000 if price_val < 1000 else price_val

    noise = {"bed", "beds", "bedroom", "bedrooms", "under", "below", "above", "max", "flat", "house", "terrace", "with", "near", "from"}
    area_keywords = [w for w in re.split(r"[\s,]+", query) if len(w) > 3 and w not in noise and not w.isdigit() and not w.endswith("k")]

    # Join scored_properties into the displayable view first. state["properties"] is derived
    # and never persisted, so reading it raw always missed and fell through to the MCP search
    # below — which returns base listings and so dropped the valuation fields the card shows.
    attach_joined(state)
    source = state.get("properties")
    if not source:
        result = invoke_tool("search_property_listings", {"max_price": max_price, "count": 10})
        source = result.get("listings", [])

    results = []
    for listing in source:
        if listing["price"] > max_price:
            continue
        if listing["bedrooms"] < min_beds:
            continue
        if area_keywords:
            addr = listing["address"].lower()
            if not any(kw in addr for kw in area_keywords):
                continue
        results.append(listing)

    return {"properties": results, "total": len(results), "source": state.get("region_config", {}).get("partners", {}).get("property", "MCP"), "max_budget": max_price}
