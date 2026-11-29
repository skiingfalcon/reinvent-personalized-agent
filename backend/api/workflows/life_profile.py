"""Life profile events — state mutations that use intelligence/ for decisions.

EVENTS:
  event_generate_life_profile   — reads transactions, delegates inference to intent_engine
  event_pull_suburb_data        — loads suburbs from DDB, scores against priorities
  event_generate_dream_brief    — delegates to enrichment.generate_dream_brief
  event_life_change_expecting   — delegates to intent_engine.apply_life_change
  event_life_change_new_job     — delegates to intent_engine.apply_life_change
"""
import json
import os

from config import ddb
from memory import write_memory
from intelligence.intent_engine import infer_from_transactions, detect_gaps, apply_life_change
from intelligence.intent_engine import generate_dream_brief
from intelligence.scoring_engine import score_suburbs

LISTINGS_TABLE = os.environ.get("LISTINGS_TABLE", "housing-ecosystem-listings")
SUBURBS_TABLE = os.environ.get("SUBURBS_TABLE", "housing-ecosystem-suburbs")


def event_generate_life_profile(state: dict) -> dict:
    """Infer life stage profile from transaction data in DynamoDB."""
    profile = state.get("profile", {})
    profile_id = profile.get("id")
    if not profile_id:
        raise ValueError("Cannot build life profile: no profile loaded")
    currency = state["region_config"]["currency"]

    txn_table = ddb.Table(os.environ.get("TRANSACTIONS_TABLE", "housing-ecosystem-transactions"))
    try:
        resp = txn_table.get_item(Key={"profile_id": profile_id})
        transactions = json.loads(resp["Item"]["transactions"])
    except Exception:
        transactions = []

    if not transactions:
        return state

    # Delegate inference to intent_engine
    attributes, priorities, tips = infer_from_transactions(transactions, currency)

    # Classify life stage from category totals
    categories = {}
    for t in transactions:
        categories[t["category"]] = categories.get(t["category"], 0) + t["amount"]

    if categories.get("childcare", 0) < 0 or categories.get("family", 0) < 0:
        life_stage = "growing_family"
    elif categories.get("mortgage", 0) < 0:
        life_stage = "established_homeowner"
    elif abs(categories.get("nightlife", 0)) > 80:
        life_stage = "early_career"
    else:
        life_stage = "young_professional"

    top_attrs = [a["label"] for a in attributes[:3]]
    existing_conversation_attrs = [a for a in (state.get("life_profile") or {}).get("attributes", []) if a.get("source") == "conversation"]

    # Priority reasons (kept inline — simple label generation)
    labels = [a["label"].lower() for a in attributes]
    reasons = {}
    reasons["commute"] = "Train commuter detected" if any("commuter" in l for l in labels) else "No commute pattern"
    reasons["nature"] = "Dog owner + active lifestyle" if "dog owner" in labels else ("Active lifestyle" if any("active" in l for l in labels) else "Default")
    reasons["cafes"] = f"{currency}{abs(categories.get('cafe', 0)):.0f} cafe spend detected" if categories.get("cafe") else "No cafe spending"
    reasons["schools"] = "Childcare transactions detected" if any("child" in l or "school" in l for l in labels) else "No childcare detected"
    reasons["safety"] = "Family priority (childcare)" if priorities["safety"] >= 80 else "Default weighting"
    reasons["community"] = "Default weighting"

    state["life_profile"] = {
        "life_stage": life_stage,
        "attributes": attributes + existing_conversation_attrs,
        "priorities": priorities,
        "priority_reasons": reasons,
        "agent_message": f"Based on your transactions, you're a {life_stage.replace('_', ' ')}. Key signals: {', '.join(top_attrs).lower()}.",
    }

    # Generate savings trajectory
    affordability = state.get("affordability")
    savings_txns = [t for t in transactions if t["category"] == "savings_transfer"]
    has_mortgage = any(t["category"] == "mortgage" for t in transactions)

    if has_mortgage:
        state["savings_trajectory"] = {"current_deposit": 0, "monthly_savings": 0, "target_property": 0, "deposit_needed": 0, "months_remaining": 0, "ready": True, "milestones": [{"label": "Already a homeowner", "done": True}], "tips": ["Focus on overpayments to reduce LTV"], "savings_trend": "N/A existing homeowner"}
    elif savings_txns and affordability:
        recent = abs(savings_txns[0]["amount"]) if savings_txns else 0
        oldest = abs(savings_txns[-1]["amount"]) if len(savings_txns) > 1 else recent
        deposit_needed = int(affordability.get("max_property", 300000) * 0.15)
        current = affordability.get("savings", 0)
        remaining = max(0, deposit_needed - current)
        months = int(remaining / recent) if recent > 0 else 99
        state["savings_trajectory"] = {
            "current_deposit": current, "monthly_savings": recent,
            "target_property": affordability.get("max_property", 300000), "deposit_needed": deposit_needed,
            "months_remaining": months, "ready": current >= deposit_needed,
            "milestones": [
                {"label": "Emergency fund", "done": current > 5000},
                {"label": "LISA maxed this year", "done": current > 15000},
                {"label": "10% deposit", "done": current >= deposit_needed * 0.67},
                {"label": "15% deposit", "done": current >= deposit_needed},
            ],
            "tips": tips,
            "savings_trend": f"{currency}{oldest:,.0f}/mo \u2192 {currency}{recent:,.0f}/mo",
        }
    elif affordability:
        state["savings_trajectory"] = {"current_deposit": affordability.get("savings", 0), "monthly_savings": 0, "target_property": affordability.get("max_property", 0), "deposit_needed": int(affordability.get("max_property", 0) * 0.15), "months_remaining": 99, "ready": False, "milestones": [], "tips": tips, "savings_trend": "No regular savings detected"}

    # Delegate dream brief to enrichment
    state = generate_dream_brief(state)

    # Delegate gap detection to intent_engine
    state["gaps"] = detect_gaps(state)

    # Write memory for personalisation
    attr_labels = [a["label"] for a in attributes[:4]]
    top_priority = max(priorities, key=priorities.get) if priorities else "unknown"
    write_memory(state, f"Life profile generated. Key traits: {', '.join(attr_labels)}. Top priority: {top_priority}.")

    return state


def event_pull_suburb_data(state: dict) -> dict:
    """Load suburb scores based on life profile priorities."""
    life_profile = state.get("life_profile")
    if not life_profile or not life_profile.get("priorities"):
        priorities = {}
    else:
        priorities = life_profile.get("priorities", {})
    region = state["region"]

    table = ddb.Table(SUBURBS_TABLE)
    try:
        resp = table.get_item(Key={"region_id": region})
        suburbs_pool = json.loads(resp["Item"]["suburbs"])
    except Exception:
        suburbs_pool = []

    if not suburbs_pool:
        return state

    scored = []
    for suburb in suburbs_pool:
        if priorities:
            weighted = sum(suburb["base_scores"].get(k, 50) * (v / 100) for k, v in priorities.items())
            total_weight = sum(v / 100 for v in priorities.values())
            overall_match = int(weighted / total_weight) if total_weight > 0 else 70
        else:
            overall_match = int(sum(suburb["base_scores"].values()) / len(suburb["base_scores"]))
        scored.append({"name": suburb["name"], "overall_match": overall_match})

    scored.sort(key=lambda x: x["overall_match"], reverse=True)
    state["scored_suburbs"] = scored

    # Apply constraint scoring if constraints exist
    if state.get("constraints"):
        score_suburbs(state)

    return state


def event_generate_dream_brief(state: dict) -> dict:
    """Delegate to enrichment.generate_dream_brief."""
    return generate_dream_brief(state)


def event_life_change_expecting(state: dict) -> dict:
    """Life event: expecting a child."""
    state = apply_life_change(state, "expecting")
    if state.get("suburbs"):
        state = event_pull_suburb_data(state)
    return state


def event_life_change_new_job(state: dict) -> dict:
    """Life event: new job in CBD."""
    state = apply_life_change(state, "new_job")
    if state.get("suburbs"):
        state = event_pull_suburb_data(state)
    return state
