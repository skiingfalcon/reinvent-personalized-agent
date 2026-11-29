"""Lifecycle events: properties, salary, time, settlement, rates, resets.

EVENTS IN THIS FILE:
  pull_properties       — Fetch property listings from MCP, store in state
  salary_increase       — +10% income, recalculates affordability + best deal
  time_advance_6m       — Simulates 6 months passing, triggers rate alert
  property_browsing     — Marks journey stage as browsing
  solicitor_complete    — Advances Transact stage to complete
  rate_change           — Creates refinance opportunity alert
  insurance_gap         — Creates missing insurance alert
  lease_renewal         — Creates "buy vs renew" proactive message
  reset                 — Wipes session to DEFAULT_STATE
  reset_cache           — Clears computed fields only
  reset_profile         — Full reset including profile

PATTERN:
  State mutations that simulate life events and journey progression.
  Used by the Simulate tab buttons to demo time passing and triggers.
"""
import time

from config import (
    DEFAULT_STATE,
    RATE_SAVING_FACTOR, LTV_IMPROVEMENT_FACTOR, EQUITY_MULTIPLIER,
    PROPERTY_VALUE_MULTIPLIER, DEFAULT_RATE,
)
from partners import invoke_tool
from memory import clear_memories


def event_pull_properties(state: dict) -> dict:
    """Load properties from listings table, score against constraints, store scored IDs."""
    import boto3
    import json as _json
    from boto3.dynamodb.conditions import Attr

    profile = state.get("profile", {})
    max_price = state["affordability"]["max_property"] if state.get("affordability") else (profile.get("max_budget") or 320000)
    region = state.get("region", "uk")

    # Read listings directly from DDB (same pattern as suburbs)
    listings_table = boto3.resource("dynamodb").Table("housing-ecosystem-listings")
    resp = listings_table.scan(FilterExpression=Attr("region").eq(region))
    all_listings = resp.get("Items", [])

    # Filter by budget
    listings = [p for p in all_listings if int(p.get("price", 0)) <= max_price]

    # Score against constraints
    constraints = state.get("constraints") or []
    tradeoffs = state.get("tradeoffs") or []
    # Build tradeoff lookup
    dropped = {t["constraint_id"] for t in tradeoffs if t.get("type") == "drop"}
    prefer_map = {}  # {constraint_id: multiplier}
    for t in tradeoffs:
        if t.get("type") == "prefer":
            prefer_map[t["prefer"]] = 2.0
            prefer_map[t["over"]] = 0.5

    scored = []
    if constraints:
        from intelligence.scoring_engine import evaluate_property, compute_weight, BASE_SCORE_WEIGHT, CONSTRAINT_SCORE_WEIGHT
        active_constraints = [c for c in constraints if c.get("id") not in dropped]
        for prop in listings:
            base_score = int(prop.get("match_score", 70))
            score_total = 0
            weight_total = 0
            reasons = []
            for c in active_constraints:
                result = evaluate_property(c, prop)
                w = compute_weight(c, state)
                # Apply prefer multiplier
                w *= prefer_map.get(c.get("id"), 1.0)
                score_total += result["score"] * w
                weight_total += 100 * w
                if result["status"] == "met":
                    reasons.append(result["detail"])
            if weight_total > 0:
                c_pct = int(score_total * 100 / weight_total)
                final_score = int(base_score * BASE_SCORE_WEIGHT + c_pct * CONSTRAINT_SCORE_WEIGHT)
            else:
                final_score = base_score
            scored.append({"listing_id": prop["listing_id"], "match_score": final_score, "match_reasons": reasons[:3]})
    else:
        for prop in listings:
            scored.append({"listing_id": prop["listing_id"], "match_score": int(prop.get("match_score", 70)), "match_reasons": []})

    scored.sort(key=lambda x: x["match_score"], reverse=True)
    state["scored_properties"] = scored

    if state["journey"]["stages"][0]["status"] == "future":
        state["journey"]["stages"][0]["status"] = "in_progress"
    state["journey"]["stages"][0]["detail"] = f"{len(scored)} properties scored"

    return state


def event_salary_increase(state: dict) -> dict:
    """Simulate a 10% salary increase — recalculates borrowing power."""
    if state.get("affordability"):
        income = state["affordability"]["income"]
        new_income = int(income * 1.10)
        multiplier = state.get("region_config", {}).get("terminology", {}).get("multiplier", 4.5)
        state["affordability"]["income"] = new_income
        state["affordability"]["borrowing_power"] = int(new_income * multiplier)
        state["affordability"]["max_property"] = int(new_income * multiplier) + state["affordability"].get("savings", 0)
        state["affordability"]["monthly_payment"] = int(state["affordability"]["borrowing_power"] / 240)
    if state.get("readiness"):
        state["readiness"]["signals"].append({"type": "salary", "text": "New salary increase detected (+10%)", "icon": "\U0001f4b0"})
        state["readiness"]["score"] = min(100, state["readiness"]["score"] + 5)
    return state


def event_time_advance_6m(state: dict) -> dict:
    """Advance time 6 months — triggers rate expiry alert with switching options."""
    affordability = state.get("affordability")
    currency = state["region_config"]["currency"]
    monthly_payment = affordability["monthly_payment"] if affordability else 1200
    saving = int(monthly_payment * RATE_SAVING_FACTOR)
    property_value = int(affordability["borrowing_power"] * PROPERTY_VALUE_MULTIPLIER) if affordability else 310000
    ltv = int(affordability["ltv"] * LTV_IMPROVEMENT_FACTOR) if affordability else 65
    equity = property_value - (int(affordability["borrowing_power"] * EQUITY_MULTIPLIER) if affordability else 200000)

    state["alerts"].insert(0, {
        "id": f"alert-{int(time.time())}", "type": "rate",
        "title": "Your fixed rate ends in 90 days",
        "subtitle": f"Current rate: {affordability['dti'] + 4.0:.1f}% \u00b7 Ends: 15 Jul 2028" if affordability else f"Current rate: {DEFAULT_RATE}% \u00b7 Ends: 15 Jul 2028",
        "highlight": f"You could save {currency}{saving}/month by switching",
        "data": {"property_value": property_value, "growth": "+8%", "ltv": ltv, "equity": equity},
        "options": [
            {"name": "2-year fix at 3.2%", "detail": f"Save {currency}{saving}/mo \u00b7 {currency}{saving*24:,} over term"},
            {"name": "5-year fix at 3.5%", "detail": f"Save {currency}{int(saving*0.85)}/mo \u00b7 Rate security"},
            {"name": "Tracker at 3.0%", "detail": f"Save {currency}{int(saving*1.1)}/mo \u00b7 Variable"},
        ],
        "cta": "Switch in one click", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    state["journey"]["stages"][5] = {"name": "Refinance", "status": "in_progress", "detail": "Rate alert triggered"}
    return state


def event_property_browsing(state: dict) -> dict:
    """Simulate property portal browsing detection — boosts readiness score."""
    if state.get("readiness"):
        state["readiness"]["signals"].append({"type": "portal", "text": "New property browsing session detected (12 properties viewed)", "icon": "\U0001f440"})
        state["readiness"]["score"] = min(100, state["readiness"]["score"] + 3)
    return state


def event_solicitor_complete(state: dict) -> dict:
    """Mark settlement as complete — advances journey to Protect stage."""
    state["journey"]["stages"][2] = {"name": "Transact and Settle", "status": "complete", "detail": "Settlement complete", "sub": "All checks passed \u2713"}
    state["journey"]["stages"][3] = {"name": "Protect and Insure", "status": "in_progress", "detail": "Preparing insurance quotes"}
    state["journey"]["current_stage"] = 4
    state["journey"]["agent_message"] = "Settlement complete! I'm now getting insurance quotes for your new home."
    state["alerts"].insert(0, {"id": f"alert-{int(time.time())}", "type": "journey", "title": "Settlement complete \U0001f389", "subtitle": "All parties confirmed. Keys ready for collection.", "highlight": "Next: I'm arranging buildings insurance", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ")})
    return state


def event_rate_change(state: dict) -> dict:
    """Central bank rate cut — creates alert with switching opportunity."""
    currency = state["region_config"]["currency"]
    central_bank = state["region_config"]["terminology"]["central_bank"]
    state["alerts"].insert(0, {"id": f"alert-{int(time.time())}", "type": "rate", "title": f"{central_bank} rate cut: -0.25%", "subtitle": "Your tracker would drop accordingly", "highlight": f"Switching to tracker could save {currency}180/month", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ")})
    return state


def event_insurance_gap(state: dict) -> dict:
    """Detect missing buildings insurance — creates protect alert."""
    currency = state["region_config"]["currency"]
    state["alerts"].insert(0, {"id": f"alert-{int(time.time())}", "type": "protect", "title": "Insurance gap detected", "subtitle": "No buildings insurance found for your property", "highlight": f"Required by your lender. I've found 3 quotes from {currency}18/mo.", "cta": "View quotes", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ")})
    return state


def event_lease_renewal(state: dict) -> dict:
    """Lease renewal notice — boosts readiness and suggests buying."""
    if state.get("readiness"):
        state["readiness"]["signals"].append({"type": "lease", "text": "Lease renewal notice received \u2014 60 days to decide", "icon": "\u26a0\ufe0f"})
        state["readiness"]["score"] = min(100, state["readiness"]["score"] + 5)
        state["readiness"]["agent_message"] = "Your lease renewal just arrived. This could be the perfect time to buy instead of renewing."
    return state


def event_reset(state: dict) -> dict:
    """Full reset — clears all state, AgentCore memory, and agent session."""
    from config import logger
    clear_memories(state)
    # Stop the AgentCore runtime session so agent forgets conversation history
    try:
        import boto3 as _boto3
        from config import REGION
        from chat import AGENT_RUNTIME_ARN, build_runtime_session_id
        _ac = _boto3.client("bedrock-agentcore", region_name=REGION)
        region = state.get("region", "uk")
        session_id = state.get("_session_id")
        if session_id:
            # Shared builder, never a copy: this must be the id chat invokes, or the reset stops a
            # session nobody is using and the except below swallows it as a warning.
            runtime_session_id = build_runtime_session_id(region, session_id)
            logger.info(f'{{"action":"stop_runtime_session","runtime_session_id":"{runtime_session_id}","arn":"{AGENT_RUNTIME_ARN}"}}')
            _ac.stop_runtime_session(agentRuntimeArn=AGENT_RUNTIME_ARN, runtimeSessionId=runtime_session_id)
            logger.info('{"action":"stop_runtime_session_success"}')
    except Exception as e:
        logger.warning(f'{{"action":"stop_runtime_session_failed","error":"{e}"}}')
    region = state["region"]
    profile = state.get("profile")
    new_state = {**DEFAULT_STATE, "region": region, "chat_history": []}
    if profile:
        new_state["profile"] = profile
    return new_state


def event_reset_cache(state: dict) -> dict:
    """Clear the config cache (regions, intents, profiles). Forces re-read from DynamoDB."""
    from config import _cache
    _cache.clear()
    return state


def event_reset_profile(state: dict) -> dict:
    """Reset state but keep current profile and region."""
    clear_memories(state)
    # Stop agent conversation
    try:
        import boto3 as _boto3
        from config import REGION, logger
        from chat import AGENT_RUNTIME_ARN, build_runtime_session_id
        region = state.get("region", "uk")
        session_id = state.get("_session_id")
        if session_id:
            # Same reason as event_reset above: shared builder, never a copy of the formula.
            runtime_session_id = build_runtime_session_id(region, session_id)
            _boto3.client("bedrock-agentcore", region_name=REGION).stop_runtime_session(
                agentRuntimeArn=AGENT_RUNTIME_ARN, runtimeSessionId=runtime_session_id)
    except Exception as e:
        from config import logger
        logger.warning(f'{{"action":"stop_session_failed","error":"{e}"}}')
    profile = state.get("profile")
    region = state["region"]
    new_state = {**DEFAULT_STATE, "region": region, "alerts": [], "chat_history": []}
    if profile:
        new_state["profile"] = profile
    return new_state
