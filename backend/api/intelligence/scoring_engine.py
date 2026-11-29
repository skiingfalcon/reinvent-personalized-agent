"""Scoring engine — rank suburbs and properties against constraints.

Formula produces the number + match reasons. AI enrichment (future) adds narrative.
Deterministic scoring is testable and fast. AI is additive, not blocking.

RESPONSIBILITY: Given constraints + data, produce ranked scores.
NOT RESPONSIBLE FOR: Deciding what constraints exist (that's intent_engine).

EXPORTED:
  score_suburbs(state)                    → re-rank scored_suburbs in state
  score_properties(state)                 → re-rank properties in state
  evaluate_suburb(constraint, suburb)     → {status, detail, score}
  evaluate_property(constraint, prop)     → {status, detail, score}
  compute_weight(constraint, state)       → int
  normalise_value(constraint)             → dict
  normalise_subtype(subtype)              → str
"""
import json

import boto3

# --- Constants ---

# WHY: Walking time thresholds for school/station proximity evaluation
DEFAULT_SCHOOL_WALK_MINS = 15
DEFAULT_STATION_WALK_MINS = 10
DEFAULT_GARDEN_MIN_SQM = 40

# WHY: Partial match thresholds — how far above target before "unmet"
PARTIAL_THRESHOLD_MULTIPLIER = 1.5   # School: up to 1.5x target = partial
STATION_PARTIAL_MULTIPLIER = 2.0     # Station: wider range (transport hubs vary)
BUDGET_STRETCH_THRESHOLD = 1.15      # Up to 15% above budget = partial
GARDEN_PARTIAL_THRESHOLD = 0.6       # Garden at 60%+ of target = partial

# WHY: Final score blend — how much constraint evaluation vs base priority score matters
BASE_SCORE_WEIGHT = 0.4              # Life profile priority contribution
CONSTRAINT_SCORE_WEIGHT = 0.6        # Constraint evaluation contribution

# WHY: Priority language → numeric weight for scoring formula
PRIORITY_BASE_WEIGHT = {"must": 6, "important": 4, "nice_to_have": 2}
MAX_WEIGHT = 10

# WHY: Maps constraint subtypes to life_profile attribute keywords.
# When a transaction-derived attribute confirms a constraint, we boost its weight.
# Example: "dog owner" attribute + "garden" constraint = stronger signal.
LIFE_DNA_SIGNALS = {
    "school_proximity": ["school run", "school", "children", "kid", "parent"],
    "station_proximity": ["commuter", "train", "public transport", "rail"],
    "garden": ["garden", "outdoor", "dog owner", "pet", "nature"],
    "parking": ["car", "driver", "commute by car"],
    "noise": ["quiet", "introvert", "home worker", "remote"],
    "budget": [],
}


def normalise_value(constraint: dict) -> dict:
    """Convert any constraint value format into a canonical dict shape.

    WHY: The agent writes constraints in varied formats depending on LLM output:
      - Sometimes a string: "Wellsway School"
      - Sometimes a bool: true (for "needs garden")
      - Sometimes a number: 500000 (for budget)
      - Sometimes already a dict: {"school": "Wellsway", "max_walk_mins": 15}

    This function normalises ALL formats to a dict so evaluators don't need
    to handle multiple shapes. The canonical dict always has named keys
    matching what the evaluator expects.

    Examples:
      {subtype: "school_proximity", value: "Wellsway"} → {"school": "Wellsway", "max_walk_mins": 15}
      {subtype: "garden", value: true}                 → {"min_sqm": 40}
      {subtype: "budget", value: 500000}               → {"max_price": 500000}
      {subtype: "noise", value: "quiet"}               → {"quiet": true}
    """
    value = constraint.get("value", {})
    if isinstance(value, dict):
        return value
    subtype = constraint.get("subtype", "")
    if subtype in ("school", "school_proximity") and isinstance(value, str):
        return {"school": value, "max_walk_mins": DEFAULT_SCHOOL_WALK_MINS}
    if subtype in ("station", "station_proximity") and isinstance(value, str):
        return {"max_walk_mins": DEFAULT_STATION_WALK_MINS}
    if subtype in ("garden",) and isinstance(value, bool):
        return {"min_sqm": DEFAULT_GARDEN_MIN_SQM if value else 0}
    if subtype in ("parking",) and isinstance(value, bool):
        return {"parking_required": value}
    if subtype in ("noise",) and isinstance(value, str):
        return {"quiet": value == "quiet"}
    if subtype in ("budget", "max_price") and isinstance(value, (int, float)):
        return {"max_price": int(value)}
    if subtype in ("move_by", "timeline") and isinstance(value, str):
        return {"target": value}
    return {"raw": value}


def normalise_subtype(subtype: str) -> str:
    """Map agent's short/variant subtypes to canonical names.

    WHY: The agent sometimes writes "school" instead of "school_proximity",
    or "max_price" instead of "budget". This maps all variants to the
    canonical form used by evaluators.
    """
    mapping = {"school": "school_proximity", "station": "station_proximity", "move_by": "timeline", "max_price": "budget"}
    return mapping.get(subtype, subtype)


def evaluate_suburb(constraint: dict, suburb: dict) -> dict:
    """Evaluate one constraint against one suburb.

    Returns {status, detail, score} where:
      - status: "met" | "partial" | "unmet"
      - detail: human-readable explanation (e.g. "Wellsway School — 8 min walk")
      - score: 0-100 numeric (100 = perfectly met, 0 = completely unmet)

    Each subtype has its own evaluation logic with thresholds defined
    by the constants above.
    """
    subtype = normalise_subtype(constraint.get("subtype", ""))
    value = normalise_value(constraint)

    if subtype == "school_proximity":
        target_school = (value.get("school") or value.get("school_name") or "").lower()
        max_walk = value.get("max_walk_mins", 15)
        schools = suburb.get("schools", [])
        if target_school:
            match = next((s for s in schools if target_school in s["name"].lower()), None)
        else:
            match = min(schools, key=lambda s: s["walk_mins"]) if schools else None
        if match:
            walk = match["walk_mins"]
            if walk <= max_walk:
                return {"status": "met", "detail": f"{match['name']} — {walk} min walk", "score": 100}
            elif walk <= max_walk * PARTIAL_THRESHOLD_MULTIPLIER:
                return {"status": "partial", "detail": f"{match['name']} — {walk} min (target: {max_walk})", "score": 60}
            return {"status": "unmet", "detail": f"{match['name']} — {walk} min (too far)", "score": 30}
        if schools:
            best = min(schools, key=lambda s: s["walk_mins"])
            return {"status": "unmet", "detail": f"Nearest: {best['name']} ({best['walk_mins']} min)", "score": 20}
        return {"status": "unmet", "detail": "No school data", "score": 10}

    elif subtype == "station_proximity":
        max_walk = value.get("max_walk_mins", 10)
        stations = suburb.get("stations", [])
        if stations:
            best = min(stations, key=lambda s: s["walk_mins"])
            walk = best["walk_mins"]
            if walk <= max_walk:
                return {"status": "met", "detail": f"{best['name']} — {walk} min walk", "score": 100}
            elif walk <= max_walk * STATION_PARTIAL_MULTIPLIER:
                return {"status": "partial", "detail": f"{best['name']} — {walk} min (target: {max_walk})", "score": 50}
            return {"status": "unmet", "detail": f"{best['name']} — {walk} min (too far)", "score": 20}
        return {"status": "unmet", "detail": "No station data", "score": 10}

    elif subtype == "garden":
        size = suburb.get("avg_garden_size", "medium")
        size_map = {"large": 100, "medium": 60, "small": 30}
        score = size_map.get(size, 50)
        status = "met" if score >= 80 else "partial" if score >= 50 else "unmet"
        return {"status": status, "detail": f"Garden size: {size}", "score": score}

    elif subtype == "parking":
        suburb_parking = suburb.get("parking", "")
        if "driveway" in suburb_parking or "garage" in suburb_parking:
            return {"status": "met", "detail": f"Parking: {suburb_parking}", "score": 100}
        elif "permit" in suburb_parking or "residential" in suburb_parking:
            return {"status": "partial", "detail": f"Parking: {suburb_parking}", "score": 60}
        return {"status": "unmet", "detail": f"Parking: {suburb_parking}", "score": 30}

    elif subtype == "noise":
        noise = suburb.get("noise_level", "moderate")
        if noise == "low":
            return {"status": "met", "detail": "Quiet area", "score": 100}
        elif noise == "moderate":
            return {"status": "partial", "detail": "Moderate noise", "score": 60}
        return {"status": "unmet", "detail": "Noisy area", "score": 30}

    elif subtype == "budget":
        max_price = value.get("max_price", 999999999)
        median = suburb.get("median_price", 0)
        if median <= max_price:
            return {"status": "met", "detail": f"Median {median:,} within budget", "score": 100}
        elif median <= max_price * BUDGET_STRETCH_THRESHOLD:
            return {"status": "partial", "detail": f"Median {median:,} slightly above", "score": 60}
        return {"status": "unmet", "detail": f"Median {median:,} above budget", "score": 20}

    return {"status": "partial", "detail": "", "score": 50}


def evaluate_property(constraint: dict, prop: dict) -> dict:
    """Evaluate one constraint against one property.

    Same contract as evaluate_suburb but operates on property-level data
    (nearest_school, nearest_station, garden_sqm, parking, noise, price)
    rather than suburb-level aggregates.
    """
    subtype = normalise_subtype(constraint.get("subtype", ""))
    value = normalise_value(constraint)

    if subtype == "school_proximity":
        target_school = (value.get("school") or value.get("school_name") or "").lower()
        max_walk = value.get("max_walk_mins", 15)
        nearest = prop.get("nearest_school") or {}
        school_name = nearest.get("name", "")
        walk = nearest.get("walk_mins", 99)
        if target_school and target_school in school_name.lower():
            if walk <= max_walk:
                return {"status": "met", "detail": f"{school_name} — {walk} min walk", "score": 100}
            elif walk <= max_walk * PARTIAL_THRESHOLD_MULTIPLIER:
                return {"status": "partial", "detail": f"{school_name} — {walk} min (target: {max_walk})", "score": 60}
            return {"status": "unmet", "detail": f"{school_name} — {walk} min (too far)", "score": 25}
        elif not target_school and walk <= max_walk:
            return {"status": "met", "detail": f"{school_name} — {walk} min walk", "score": 90}
        elif walk <= max_walk:
            return {"status": "partial", "detail": f"Nearest: {school_name} ({walk} min) — not target", "score": 40}
        return {"status": "unmet", "detail": "Target school not nearby", "score": 15}

    elif subtype == "station_proximity":
        max_walk = value.get("max_walk_mins", 10)
        nearest = prop.get("nearest_station") or {}
        station_name = nearest.get("name", "Unknown")
        walk = nearest.get("walk_mins", 99)
        if walk <= max_walk:
            return {"status": "met", "detail": f"{station_name} — {walk} min walk", "score": 100}
        elif walk <= max_walk * STATION_PARTIAL_MULTIPLIER:
            return {"status": "partial", "detail": f"{station_name} — {walk} min (target: {max_walk})", "score": 50}
        return {"status": "unmet", "detail": f"{station_name} — {walk} min (too far)", "score": 15}

    elif subtype == "garden":
        min_sqm = value.get("min_sqm", 0)
        garden = prop.get("garden_sqm", 0)
        if garden >= min_sqm:
            return {"status": "met", "detail": f"{garden}sqm garden", "score": 100}
        elif garden >= min_sqm * GARDEN_PARTIAL_THRESHOLD:
            return {"status": "partial", "detail": f"{garden}sqm (want {min_sqm})", "score": 55}
        return {"status": "unmet", "detail": f"{garden}sqm (want {min_sqm})", "score": 20}

    elif subtype == "parking":
        parking = prop.get("parking")
        if not parking:
            return {"status": "partial", "detail": "No parking data", "score": 50}
        if "driveway" in parking or "garage" in parking:
            return {"status": "met", "detail": f"Parking: {parking}", "score": 100}
        elif parking and parking not in ("none", "street (paid)"):
            return {"status": "partial", "detail": f"Parking: {parking}", "score": 60}
        return {"status": "partial", "detail": f"Parking: {parking or 'street'}", "score": 50}

    elif subtype == "noise":
        noise = prop.get("noise")
        if not noise:
            return {"status": "partial", "detail": "No noise data", "score": 50}
        if noise == "quiet street":
            return {"status": "met", "detail": "Quiet street", "score": 100}
        elif noise == "moderate":
            return {"status": "partial", "detail": "Moderate noise", "score": 60}
        return {"status": "unmet", "detail": f"Noise: {noise}", "score": 30}

    elif subtype == "budget":
        max_price = value.get("max_price", 999999999)
        price = prop.get("price", 0)
        if price <= max_price:
            return {"status": "met", "detail": "Within budget", "score": 100}
        elif price <= max_price * BUDGET_STRETCH_THRESHOLD:
            return {"status": "partial", "detail": "Slightly above budget", "score": 60}
        return {"status": "unmet", "detail": "Above budget", "score": 20}

    return {"status": "partial", "detail": "", "score": 50}


def compute_weight(constraint: dict, state: dict) -> int:
    """Compute dynamic weight for a constraint in the scoring formula.

    Weight is determined by:
      1. Base priority ("must" = 6, "important" = 4, "nice_to_have" = 2)
      2. Life DNA boost (+2 if transaction attributes confirm this need)
      3. Entity boost (+1 for children's must constraints)

    WHY dynamic weighting: A "must" constraint for a child's school where
    spending data confirms school-age children should score higher than a
    "must" constraint with no supporting evidence.
    """
    priority = constraint.get("priority", "important")
    base = PRIORITY_BASE_WEIGHT.get(priority, 4)

    # Boost from Life DNA: spending pattern validates the constraint
    life_profile = state.get("life_profile") or {}
    attributes = life_profile.get("attributes") or []
    if attributes:
        subtype = normalise_subtype(constraint.get("subtype", ""))
        signals = LIFE_DNA_SIGNALS.get(subtype, [])
        attr_text = " ".join(a.get("label", "").lower() for a in attributes)
        if any(signal in attr_text for signal in signals):
            base += 2

    # Boost for children: school/safety constraints for kids are non-negotiable
    entity = constraint.get("for", "household")
    if entity in ("kid", "child", "children") and priority == "must":
        base += 1

    return min(base, MAX_WEIGHT)


def score_suburbs(state: dict) -> None:
    """Re-score all suburbs using constraints + priorities. Writes scored_suburbs to state.

    Algorithm:
      1. Read suburb base data from DDB
      2. For each suburb, compute base_score from life profile priorities
      3. Evaluate each active constraint against the suburb
      4. Blend: final = base_score × 0.4 + constraint_score × 0.6
      5. Sort by final score descending
      6. Write back to state["scored_suburbs"]

    Respects trade-offs: dropped constraints are excluded, preferred constraints
    get 2x weight, deprioritised constraints get 0.5x weight.
    """
    scored_suburbs = state.get("scored_suburbs")
    if not scored_suburbs:
        return

    constraints = state.get("constraints") or []
    if not constraints:
        return

    region = state.get("region", "uk")

    suburbs_table = boto3.resource("dynamodb").Table("housing-ecosystem-suburbs")
    try:
        resp = suburbs_table.get_item(Key={"region_id": region})
        suburbs_pool = json.loads(resp["Item"]["suburbs"])
    except Exception:
        return

    suburb_map = {s["name"]: s for s in suburbs_pool}
    priorities = (state.get("life_profile") or {}).get("priorities") or state.get("constraint_priorities") or {}

    # Build tradeoff lookup
    tradeoffs = state.get("tradeoffs") or []
    dropped = {t["constraint_id"] for t in tradeoffs if t.get("type") == "drop"}
    prefer_map = {}
    for t in tradeoffs:
        if t.get("type") == "prefer":
            prefer_map[t["prefer"]] = 2.0
            prefer_map[t["over"]] = 0.5

    active_constraints = [c for c in constraints if c.get("id") not in dropped]

    new_scored = []
    for entry in scored_suburbs:
        suburb = suburb_map.get(entry["name"])
        if not suburb:
            new_scored.append(entry)
            continue

        # Base score from life profile priorities
        scores = suburb.get("base_scores", {})
        if priorities:
            weighted = sum(scores.get(k, 50) * (v / 100) for k, v in priorities.items())
            total_weight = sum(v / 100 for v in priorities.values())
            base_score = int(weighted / total_weight) if total_weight > 0 else 70
        else:
            base_score = int(sum(scores.values()) / max(len(scores), 1))

        # Constraint evaluation
        c_score_total = 0
        c_weight_total = 0
        reasons = []
        for c in active_constraints:
            result = evaluate_suburb(c, suburb)
            w = compute_weight(c, state)
            w *= prefer_map.get(c.get("id"), 1.0)
            c_score_total += result["score"] * w
            c_weight_total += 100 * w
            if result["status"] == "met":
                reasons.append(result["detail"])

        # Blend base + constraint scores
        if c_weight_total > 0:
            c_pct = int(c_score_total * 100 / c_weight_total)
            final_score = int(base_score * BASE_SCORE_WEIGHT + c_pct * CONSTRAINT_SCORE_WEIGHT)
        else:
            final_score = base_score

        new_scored.append({"name": entry["name"], "overall_match": final_score, "match_reasons": reasons[:3]})

    new_scored.sort(key=lambda x: x["overall_match"], reverse=True)
    state["scored_suburbs"] = new_scored


def score_properties(state: dict) -> None:
    """Re-score properties with per-constraint evaluation.

    Similar to score_suburbs but operates at property level and attaches
    per-constraint results (status, detail, weight) for UI display.
    Also preserves original score for reset when constraints are removed.
    """
    properties = state.get("properties")
    if not properties:
        return

    constraints = state.get("constraints") or []

    # No constraints → reset to original scores
    if not constraints:
        for prop in properties:
            prop.pop("constraint_results", None)
            prop["match_score"] = prop.get("_original_match_score", prop.get("match_score", 70))
        return

    for prop in properties:
        if "_original_match_score" not in prop:
            prop["_original_match_score"] = prop.get("match_score", 70)
        base_score = prop["_original_match_score"]

        constraint_results = []
        score_total = 0
        weight_total = 0
        for c in constraints:
            result = evaluate_property(c, prop)
            result["constraint_name"] = c.get("label", c.get("id", ""))
            result["entity"] = c.get("for", "household")
            result["priority"] = c.get("priority", "important")
            w = compute_weight(c, state)
            result["weight"] = w
            constraint_results.append(result)
            score_total += result["score"] * w
            weight_total += 100 * w

        if weight_total > 0:
            c_pct = int(score_total * 100 / weight_total)
            prop["match_score"] = int(base_score * BASE_SCORE_WEIGHT + c_pct * CONSTRAINT_SCORE_WEIGHT)
        prop["constraint_results"] = constraint_results

    properties.sort(key=lambda x: x.get("match_score", 0), reverse=True)
