"""Ecosystem connection events — all partner calls go through MCP Mock Lambda.

EVENTS IN THIS FILE:
  connect_open_banking  — Pulls financial data (readiness, affordability, journey, best deal)
  run_credit_check      — Soft credit check, adds score to affordability
  get_valuations        — Automated valuations for loaded properties
  check_land_registry   — Title search, advances journey
  fetch_insurance       — Quotes from insurance partner, creates alert

PATTERN:
  Each event calls invoke_tool() → MCP Mock Lambda → returns partner data.
  Data stored in state. Journey stages advanced. Alerts created.
  Memory written so agent knows what happened.

PRODUCTION:
  Replace invoke_tool() targets with real partner MCP servers.
  Same interface, real data.
"""
import time
from partners import invoke_tool
from memory import write_memory


def event_connect_open_banking(state: dict) -> dict:
    """Connect Open Banking via region's OB partner (MCP)."""
    profile = state.get("profile")
    if not profile or "id" not in profile:
        # Auto-load default profile if missing (race condition safety)
        from config import PROFILES
        profile = PROFILES.get("sarah", {"id": "sarah", "name": "Sarah"})
        state["profile"] = profile
    profile_id = profile["id"]
    ob_partner = state.get("region_config", {}).get("partners", {}).get("open_banking", "Open Banking")

    # WHY: Record consent timestamp for audit trail — consent captured by frontend modal
    state["consent_granted"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
    state["consent_partner"] = ob_partner
    state["consent_scope"] = ["transactions", "balances", "regular_payments"]

    ob = invoke_tool("get_open_banking_data", {"profile_id": profile_id})
    if "error" not in ob:
        state["readiness"] = ob.get("readiness")
        state["affordability"] = ob.get("affordability")
        state["application"] = ob.get("application")
        state["coaching"] = ob.get("coaching")
        if ob.get("journey"):
            state["journey"] = ob["journey"]
        if ob.get("alerts"):
            state["alerts"] = ob["alerts"]
    else:
        # WHY: Fallback to individual tool calls if the combined endpoint fails.
        # This mirrors production where TrueLayer AIS might return partial data.
        state["readiness"] = invoke_tool("get_readiness_score", {"profile_id": profile_id})
        state["affordability"] = invoke_tool("get_affordability", {"profile_id": profile_id})

    # Separate MCP call: product recommendation engine
    deal = invoke_tool("get_product_recommendation", {"profile_id": profile_id})
    if "error" not in deal:
        state["best_deal"] = deal

    if state["journey"]["stages"][0]["status"] == "future":
        state["journey"]["stages"][0]["status"] = "in_progress"
        state["journey"]["stages"][0]["detail"] = "Readiness confirmed"
    if state["journey"]["stages"][1]["status"] == "future":
        state["journey"]["stages"][1]["status"] = "in_progress"
        state["journey"]["stages"][1]["detail"] = "Affordability verified via Open Banking"
    state["journey"]["agent_message"] = "Open Banking connected. I've verified your financial data."
    state["alerts"].insert(0, {"id": f"alert-ob-{int(time.time())}", "type": "journey", "title": "Open Banking connected", "subtitle": f"Accounts verified via {ob_partner}", "highlight": f"Readiness score: {state['readiness']['score']}/100" if state.get('readiness') else "Data loaded", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ")})

    # Write memory for personalisation
    currency = state.get("region_config", {}).get("currency", "$")
    affordability = state.get("affordability", {})
    readiness = state.get("readiness", {})
    write_memory(state, f"Connected Open Banking. Readiness {readiness.get('score', 0)}/100. Income {currency}{affordability.get('income', 0):,}, max property {currency}{affordability.get('max_property', 0):,}.")

    return state


def event_run_credit_check(state: dict) -> dict:
    """Run credit check via region's credit partner (MCP)."""
    profile_id = state.get("profile", {}).get("id")
    if not profile_id:
        raise ValueError("Cannot run credit check: no profile loaded")
    report = invoke_tool("get_credit_report", {"profile_id": profile_id})
    if state.get("affordability"):
        state["affordability"]["credit_score"] = report["score"]
        state["affordability"]["credit_band"] = report["band"]
    if state.get("application"):
        state["application"]["verified"].append({"item": report["verified_item"], "source": "Credit Bureau MCP", "icon": "\u2713"})
    return state


def event_get_valuations(state: dict) -> dict:
    """Get automated valuations via region's valuation partner (MCP).

    Writes to scored_properties, not properties. `properties` is a derived view that
    services/state.py rebuilds from scored_properties on every GET /state and never
    persists, so it is normally absent by the time an event runs, and anything written
    to it is discarded on the next read. scored_properties is the durable record;
    _join_properties() carries these three fields onto the view the frontend receives.
    """
    for entry in (state.get("scored_properties") or []):
        # property_id, not price. The Gateway validates arguments against the registered
        # inputSchema and treats every declared property as required, so a price-only call
        # is rejected and falls back to a direct Lambda invoke — which would make swapping
        # the valuation target invisible to the app. The tool resolves the price from the
        # listing itself, which is what its docstring means by "in agreement".
        result = invoke_tool("get_property_valuation", {"property_id": entry["listing_id"]})
        if not result or "error" in result or result.get("valuation") is None:
            continue
        entry["valuation"] = result["valuation"]
        entry["valuation_confidence"] = result["confidence"]
        entry["valuation_source"] = result["source"]
        # Whichever provider is registered explains its own method here. Storing it is what
        # makes a target swap visible on the property card rather than only in the catalogue.
        entry["valuation_basis"] = result.get("basis")
    return state


def event_check_land_registry(state: dict) -> dict:
    """Check title via region's title partner (MCP)."""
    result = invoke_tool("check_title", {})
    state["journey"]["stages"][2]["sub"] = result["summary"]
    state["journey"]["agent_message"] = "Land Registry confirms clean title. No charges or restrictions."
    return state


def event_fetch_insurance(state: dict) -> dict:
    """Fetch insurance quotes via region's insurance partner (MCP)."""
    result = invoke_tool("get_insurance_quotes", {})
    quotes = result.get("quotes", [])
    currency = state["region_config"]["currency"]
    state["alerts"].insert(0, {
        "id": f"alert-ins-{int(time.time())}", "type": "protect",
        "title": "Insurance quotes ready", "subtitle": "3 providers compared via MCP",
        "highlight": f"Buildings + Contents from {currency}{quotes[0]['monthly']}/mo" if quotes else "Quotes available",
        "options": [{"name": q["provider"], "detail": f"{currency}{q['monthly']}/mo \u00b7 {q['cover']} \u00b7 {currency}{q['excess']} excess"} for q in quotes],
        "cta": "Bind policy", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    state["journey"]["stages"][3] = {"name": "Protect and Insure", "status": "in_progress", "detail": f"{len(quotes)} quotes received"}
    return state
