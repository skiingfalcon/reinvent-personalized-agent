"""State service — GET /state, GET /profiles, POST /profile."""
import boto3
import json

from config import PROFILES, DEFAULT_STATE, REGIONS, get_state, save_state


def attach_joined(state: dict) -> dict:
    """Compute the displayable suburbs/properties from scored IDs (join with base data).

    Shared by GET /state, POST /profile and POST /search, so a persona switch or a search
    immediately shows the persona's scored suburbs/properties instead of blank-until-refetch.
    The joined view is never persisted — scored_suburbs/scored_properties are the record.
    """
    region = state.get("region", "uk")
    if state.get("scored_properties"):
        state["properties"] = _join_properties(state["scored_properties"], region)
    elif not state.get("properties"):
        state["properties"] = None

    if state.get("scored_suburbs"):
        state["suburbs"] = _join_suburbs(state["scored_suburbs"], region)
    elif not state.get("suburbs"):
        state["suburbs"] = None
    return state


def handle_get_state(body: dict, session_id: str) -> dict:
    """Return current session state with computed region config."""
    state = get_state(session_id)

    if not state.get("profile") and body.get("_claims"):
        claims = body["_claims"]
        name = claims.get("name", claims.get("email", "User")).split("@")[0]
        # Router passes the active profile id; do NOT parse it out of session_id
        # (sub is a hyphenated UUID and some persona ids contain hyphens).
        profile_id = body.get("_profile_id") or "sarah"
        profile = PROFILES.get(profile_id)
        state["profile"] = profile if profile else {"id": profile_id, "name": name, "email": claims.get("email", "")}
        save_state(state, session_id)

    attach_joined(state)
    return {**state, "session_id": session_id}


def handle_list_profiles(body: dict, session_id: str) -> dict:
    """Returns available personas for the profile switcher."""
    return {"profiles": list(PROFILES.values())}


def handle_switch_profile(body: dict, session_id: str) -> dict:
    """Switch persona. Returns existing session if it has data, otherwise creates fresh."""
    profile_id = body.get("profile_id", "sarah")
    profile = PROFILES.get(profile_id)
    if not profile:
        return {"error": "unknown profile"}

    state = get_state(session_id)
    if state.get("profile") and state.get("profile", {}).get("id") == profile_id:
        # Returning to a persona used before — restore its existing state (incl. chat_history),
        # and join scored suburbs/properties so they render immediately on switch.
        attach_joined(state)
        return {"status": "switched", "profile": profile, "state": {**state, "session_id": session_id}}

    region = profile.get("region", "uk")
    state = {**DEFAULT_STATE, "profile": profile, "region": region, "alerts": []}
    save_state(state, session_id)
    state["region_config"] = REGIONS[region]
    attach_joined(state)
    return {"status": "switched", "profile": profile, "state": {**state, "session_id": session_id}}


def _join_properties(scored: list, region: str) -> list:
    """Join scored IDs with base listing data from DDB."""
    from boto3.dynamodb.conditions import Attr

    listings_table = boto3.resource("dynamodb").Table("housing-ecosystem-listings")
    ids = [s["listing_id"] for s in scored]
    score_map = {s["listing_id"]: s for s in scored}

    resp = listings_table.scan(FilterExpression=Attr("region").eq(region))
    all_listings = {p["listing_id"]: p for p in resp.get("Items", [])}

    results = []
    for lid in ids:
        base = all_listings.get(lid)
        if not base:
            continue
        enrichment = score_map[lid]
        results.append({
            "listing_id": lid,
            "address": base.get("address"),
            "price": int(base.get("price", 0)),
            "type": base.get("type"),
            "bedrooms": int(base.get("bedrooms", 0)),
            "tags": base.get("tags", []),
            "match_score": enrichment["match_score"],
            "match_reasons": enrichment.get("match_reasons", []),
            "nearest_school": base.get("nearest_school"),
            "nearest_station": base.get("nearest_station"),
            "garden_sqm": int(base.get("garden_sqm", 0)),
            "noise": base.get("noise"),
            "parking": base.get("parking"),
            # Written by the get_valuations event. Absent until that partner call runs, which
            # is what keeps the valuation line off the property card until then.
            "valuation": enrichment.get("valuation"),
            "valuation_confidence": enrichment.get("valuation_confidence"),
            "valuation_source": enrichment.get("valuation_source"),
            "valuation_basis": enrichment.get("valuation_basis"),
        })
    return results


def _join_suburbs(scored: list, region: str) -> list:
    """Join scored suburb names with base suburb data from DDB."""
    suburbs_table = boto3.resource("dynamodb").Table("housing-ecosystem-suburbs")
    try:
        resp = suburbs_table.get_item(Key={"region_id": region})
        suburbs_pool = json.loads(resp["Item"]["suburbs"])
    except Exception:
        return []

    suburb_map = {s["name"]: s for s in suburbs_pool}
    results = []
    for entry in scored:
        base = suburb_map.get(entry["name"])
        if not base:
            continue
        results.append({
            "name": entry["name"],
            "overall_match": entry["overall_match"],
            "match_reasons": entry.get("match_reasons", []),
            "scores": base.get("base_scores", {}),
            "median_price": int(base.get("median_price", 0)),
            "growth_10yr": base.get("growth_10yr", ""),
            "narrative": base.get("narrative", ""),
            "schools": base.get("schools", []),
            "stations": base.get("stations", []),
            "noise_level": base.get("noise_level", ""),
            "parks": base.get("parks", []),
        })
    return results
