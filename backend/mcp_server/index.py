"""MCP Mock Server Lambda — handles tool invocations from AgentCore Gateway.

Each tool simulates a partner MCP server. AgentCore Gateway routes tool calls here
based on the tool schema registered as gateway targets.

TWO CALLERS HIT THIS LAMBDA:
  1. AgentCore Gateway (agent path): Agent discovers tools via MCP protocol,
     Gateway routes tool_use calls here. Full MCP discovery pattern. This is also
     how invoke_tool() reaches a tool whenever GATEWAY_URL is set on the api Lambda.
  2. Direct Lambda invoke (fallback path): invoke_tool() drops to a synchronous
     Lambda invoke when no Gateway is configured or the Gateway cannot serve the call.

The `context_custom` field in the invocation log tells the two apart: it carries
bedrockAgentCoreToolName for caller 1 and "None" for caller 2.

TOOLS IMPLEMENTED:
  get_open_banking_data       — TrueLayer: full Open Banking financial profile
  get_readiness_score         — Transaction-based readiness analysis
  get_affordability           — Income verification + borrowing power
  get_product_recommendation  — Personalised mortgage deal
  get_credit_report           — credit bureau: soft credit check
  search_property_listings    — property portal: filtered property search
  get_property_valuation      — Domuval: automated valuation. Valtrove, the second provider
                                Module 2 swaps to, is its own function: backend/partner_valtrove/
  get_walk_times              — Walk Score: school and station proximity
  check_title                 — Land Registry: title search
  get_insurance_quotes        — home insurers: buildings + contents quotes

DATA SOURCE:
  Pre-seeded persona data in DynamoDB profiles table. Each persona has an ob_data
  blob matching the shape a real partner API would return.

PRODUCTION PATH:
  Replace this Lambda with real MCP servers per partner. Gateway targets just
  point to different URLs. Interface stays the same.
"""
import json
import logging
import os

import boto3

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

REGION = os.environ.get("AWS_REGION", "ap-southeast-2")
PROFILES_TABLE = os.environ.get("PROFILES_TABLE", "housing-ecosystem-profiles")
TRANSACTIONS_TABLE = os.environ.get("TRANSACTIONS_TABLE", "housing-ecosystem-transactions")

ddb = boto3.resource("dynamodb", region_name=REGION)


def handler(event, context):
    """Gateway invokes this with tool arguments in event and tool_name in context."""
    import logging
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    # Tool name comes from Lambda context (set by AgentCore Gateway)
    # Format: ${target_name}___${tool_name}
    tool_name = ""
    try:
        custom = context.client_context.custom if context and hasattr(context, 'client_context') and context.client_context else {}
        raw_tool_name = custom.get('bedrockAgentCoreToolName', '') if isinstance(custom, dict) else ""
        if "___" in raw_tool_name:
            tool_name = raw_tool_name.split("___", 1)[1]
        elif raw_tool_name:
            tool_name = raw_tool_name
    except Exception:
        pass

    # Fallback for direct Lambda invoke (Simulate path) — tool_name in event
    if not tool_name:
        tool_name = event.get("tool_name") or event.get("name", "")

    # Tool input: from event directly (Gateway passes arguments as event)
    # For direct invoke path: nested under "input"
    if "input" in event and "tool_name" in event:
        tool_input = event.get("input", {})
    else:
        tool_input = {k: v for k, v in event.items() if k not in ("tool_name", "name")}

    logger.info(json.dumps({"action": "mcp_invoke", "tool_name": tool_name, "input_keys": list(tool_input.keys()), "session_id_value": tool_input.get("session_id", "NOT_PRESENT"), "context_custom": str(getattr(getattr(context, 'client_context', None), 'custom', None))[:500] if context else "no_context"}))

    tools = {
        "get_open_banking_data": tool_get_open_banking_data,
        "get_readiness_score": tool_get_readiness_score,
        "get_affordability": tool_get_affordability,
        "get_product_recommendation": tool_get_product_recommendation,
        "get_credit_report": tool_get_credit_report,
        "search_property_listings": tool_search_property_listings,
        "get_property_valuation": tool_get_property_valuation,
        "check_title": tool_check_title,
        "get_insurance_quotes": tool_get_insurance_quotes,
        "update_session": tool_update_session,
        "connect_open_banking": tool_connect_open_banking,
        "build_life_profile": tool_build_life_profile,
        "pull_suburb_data": tool_pull_suburb_data,
        "pull_properties": tool_pull_properties,
        "get_walk_times": tool_get_walk_times,
    }

    fn = tools.get(tool_name)
    if not fn:
        return {"error": f"Unknown tool: {tool_name}", "available": list(tools.keys())}

    return fn(tool_input)


def _load_profile(profile_id):
    try:
        table = ddb.Table(PROFILES_TABLE)
        resp = table.get_item(Key={"profile_id": profile_id})
        if "Item" in resp:
            return json.loads(resp["Item"]["data"])
    except Exception:
        pass
    return None


# --- TrueLayer Tools ---

def _load_transactions(profile_id):
    """The customer's seeded transaction history, or [] when there is none.

    Transactions live in their own table, keyed like the profile, the same row
    workflows/life_profile.py reads for Life DNA.
    """
    try:
        table = ddb.Table(TRANSACTIONS_TABLE)
        resp = table.get_item(Key={"profile_id": profile_id})
        if "Item" in resp:
            return json.loads(resp["Item"]["transactions"])
    except Exception:
        pass
    return []


def tool_get_open_banking_data(params):
    """TrueLayer AIS: retrieve full Open Banking account data, transactions included.

    Dream and PFM read result["transactions"]. They return only a count to their model, so the list
    never reaches a prompt through them.
    """
    profile_id = params.get("profile_id", "sarah")
    data = _load_profile(profile_id)
    if not data or "ob_data" not in data:
        return {"error": "Profile not found or no OB data"}
    return {**data["ob_data"], "transactions": _load_transactions(profile_id)}


def tool_get_readiness_score(params):
    """TrueLayer + inference: analyse transactions for home-buying readiness."""
    profile_id = params.get("profile_id", "sarah")
    data = _load_profile(profile_id)
    if data and "ob_data" in data:
        return data["ob_data"].get("readiness", {})
    return {"score": 95, "signals": [{"type": "savings", "text": "Savings rate increased 67%"}]}


def tool_get_affordability(params):
    """TrueLayer income verification: calculate borrowing power."""
    profile_id = params.get("profile_id", "sarah")
    data = _load_profile(profile_id)
    if data and "ob_data" in data:
        return data["ob_data"].get("affordability", {})
    return {"income": 58000, "savings": 60700, "borrowing_power": 261000, "max_property": 321700}


def tool_get_product_recommendation(params):
    """Product engine: personalised mortgage recommendation based on profile and market data."""
    profile_id = params.get("profile_id", "sarah")
    data = _load_profile(profile_id)
    if data and "ob_data" in data:
        return data["ob_data"].get("best_deal", {})
    return {"rate": 4.2, "type": "2-year fixed", "monthly": 1201, "total_cost": 28824, "term": "25-year term"}


# --- Credit Bureau Tool ---

def tool_get_credit_report(params):
    """Credit bureau: soft credit check."""
    return {"score": 742, "band": "Excellent", "ccjs": 0, "defaults": 0, "verified_item": "No adverse credit (0 CCJs, 0 defaults)"}


# --- Property Portal Tool ---

LISTINGS_TABLE = os.environ.get("LISTINGS_TABLE", "housing-ecosystem-listings")

def _name_only(place):
    """Drop everything but the name from a nearest_school / nearest_station record.

    The listings table stores walk_mins alongside the name. The portal's own feed is not
    allowed to hand that out - keeping it in the table means the scoring engine and the
    Discover cards, which read DynamoDB directly, are unaffected.
    """
    if not isinstance(place, dict):
        return place
    return {"name": place.get("name")} if place.get("name") else None


def tool_search_property_listings(params):
    """Search property listings with rich constraint filtering.

    Supports filtering by: region, area, max_price, min_bedrooms,
    school_name, min_garden_sqm, parking_required, max_noise, flood_zone_ok.

    The portal names the nearest school and station but does NOT return how long the walk is.
    Routing is not something a listings feed does - it is a separate partner capability, which
    is why the bank integrates a walk-times provider (get_walk_times). Filtering by walk time
    is therefore not offered here either.
    """
    # Lower-cased because the region filter below is an exact DynamoDB match and the agent's
    # system prompt shows the region upper-cased ("REGION: UK"), so a model that passes the
    # region back verbatim would match nothing and see an empty market.
    region = str(params.get("region") or "uk").strip().lower()
    max_price = params.get("max_price")
    count = params.get("count", 50)
    area = params.get("area", "").lower()
    min_bedrooms = params.get("min_bedrooms")
    school_name = params.get("school_name", "").lower()
    min_garden_sqm = params.get("min_garden_sqm")
    parking_required = params.get("parking_required", False)
    max_noise = params.get("max_noise")  # "quiet street", "moderate", "main road nearby"
    flood_zone_ok = params.get("flood_zone_ok", True)

    table = ddb.Table(LISTINGS_TABLE)
    # WHY: Filter by region at DynamoDB level to avoid full table scan
    resp = table.scan(
        FilterExpression="#r = :region",
        ExpressionAttributeNames={"#r": "region"},
        ExpressionAttributeValues={":region": region},
    )
    listings = resp.get("Items", [])

    source = "Property Portal MCP"
    results = []
    for p in listings:
        price = int(p["price"])
        if max_price and price > int(max_price):
            continue
        if area and area not in p["address"].lower():
            continue
        if min_bedrooms and int(p.get("bedrooms", 0)) < int(min_bedrooms):
            continue
        # School proximity filter
        if school_name:
            nearest = p.get("nearest_school", {})
            if school_name not in nearest.get("name", "").lower():
                continue
        # No max_school_walk / max_station_walk filters: this feed has no walk times to filter
        # on. Ask get_walk_times per candidate instead.
        # Garden filter
        if min_garden_sqm:
            if int(p.get("garden_sqm", 0)) < int(min_garden_sqm):
                continue
        # Parking filter
        if parking_required:
            if p.get("parking") in ("street", "none", "street (paid)"):
                continue
        # Noise filter
        if max_noise == "quiet street" and p.get("noise") != "quiet street":
            continue
        if max_noise == "moderate" and p.get("noise") == "main road nearby":
            continue
        # Flood zone filter
        if not flood_zone_ok and p.get("flood_zone", "none") != "none":
            continue

        result = {
            "id": p["listing_id"],
            "address": p["address"],
            "price": price,
            "type": p["type"],
            "bedrooms": int(p["bedrooms"]),
            "commute_mins": int(p["commute_mins"]),
            "match_score": int(p.get("match_score", 80)),
            "tags": p.get("tags", []),
            "school_rating": p.get("school_rating", "Good"),
            "agent_insight": p.get("agent_insight"),
            "source": source,
            # Names only - walk_mins is deliberately withheld. See the docstring.
            "nearest_school": _name_only(p.get("nearest_school")),
            "nearest_station": _name_only(p.get("nearest_station")),
            "parking": p.get("parking"),
            "garden_sqm": int(p.get("garden_sqm", 0)),
            "epc_rating": p.get("epc_rating"),
            "noise": p.get("noise"),
            "flood_zone": p.get("flood_zone", "none"),
        }
        results.append(result)

    results.sort(key=lambda x: x.get("match_score", 0), reverse=True)
    return {"listings": results[:count], "total": len(results)}


# --- Domuval Tool ---

def tool_get_property_valuation(params):
    """Domuval AVM: a desktop valuation, anchored on the asking price.

    Everything reaches this through the Gateway with property_id — the registered inputSchema
    declares that and only that, and the Gateway rejects arguments it was not told about. The
    price branch below survives for direct invokes while debugging; resolving property_id from
    the listings table is what keeps the registered schema and the handler in agreement.

    Contrast partner_valtrove/index.py, which the swap-partner exercise re-points this tool at:
    that one is a comparables model and ignores the asking price entirely. This mock anchoring on
    asking is the reason it is always 2% under and always "High" — the difference is the lesson.
    """
    price = params.get("price")

    if price is None:
        property_id = params.get("property_id")
        if property_id:
            try:
                listing = ddb.Table(LISTINGS_TABLE).get_item(Key={"listing_id": property_id}).get("Item")
            except Exception as exc:
                logger.warning(
                    json.dumps({"action": "valuation_lookup_failed", "property_id": property_id, "error": str(exc)})
                )
                return {"error": f"unable to load property: {property_id}"}
            if not listing:
                return {"error": f"property not found: {property_id}"}
            price = listing.get("price")

    if price is None:
        price = 300000

    return {
        "valuation": int(int(price) * 0.98),
        "confidence": "High",
        "source": "Domuval AVM",
        # Both providers return a `basis`, so the property card has the same line to render
        # either way and only its content changes when the target is swapped.
        "basis": "Desktop AVM, anchored on the asking price",
    }


# --- Land Registry Tool ---

def tool_check_title(params):
    """HM Land Registry: title and ownership check."""
    return {"status": "clear", "charges": 0, "restrictions": 0, "owner_since": 2019, "summary": "No charges, no restrictions. Owner since 2019."}


# --- Home Insurer Tool ---

def tool_get_insurance_quotes(params):
    """Home insurer: insurance comparison quotes."""
    return {"quotes": [
        {"provider": "Insurer A Complete", "monthly": 24, "cover": "Buildings + Contents", "excess": 500},
        {"provider": "Insurer B Home", "monthly": 28, "cover": "Buildings + Contents + Accidental", "excess": 250},
        {"provider": "Insurer C Essential", "monthly": 19, "cover": "Buildings only", "excess": 1000},
    ]}


# --- Session Update Tool (agent writes personalisation/priorities back to state) ---

SESSIONS_TABLE = os.environ.get("SESSIONS_TABLE", "housing-ecosystem-sessions")

def tool_update_session(params):
    """Update session state with constraints and/or priorities from conversation.

    The agent calls this with the FULL constraint set after extracting from conversation.
    Derives priority weights from constraints, re-scores suburbs and properties dynamically.
    """
    session_id = params.get("session_id")
    if not session_id:
        return {"error": "session_id is required"}
    constraints = params.get("constraints")
    priorities = params.get("priorities")
    tradeoffs = params.get("tradeoffs")

    sessions_table = ddb.Table(SESSIONS_TABLE)
    try:
        resp = sessions_table.get_item(Key={"session_id": session_id})
        state = json.loads(resp["Item"]["state"]) if "Item" in resp else {}
    except Exception:
        state = {}

    updated = []

    # Write constraints to state — MERGE by ID (agent sends only new/changed)
    if constraints is not None:
        # This revision is the hand-off to Module 4 memory. It changes only when the agent
        # deliberately calls update_session with preference constraints, so chat.py does not
        # need to guess from keywords. Increment even when the merged constraint is unchanged:
        # an explicit repeat may be the first time long-term memory is enabled.
        state["_preference_revision"] = int(state.get("_preference_revision") or 0) + 1
        previous_constraints = list(state.get("constraints") or [])
        existing = {c["id"]: c for c in previous_constraints}
        for c in constraints:
            if c.get("remove"):
                existing.pop(c.get("id"), None)
            else:
                existing[c["id"]] = c
        state["constraints"] = list(existing.values())
        constraints = state["constraints"]  # Use merged set for downstream logic
        updated.append(f"{len(constraints)} constraints (merged)")
        # Derive priorities from constraints
        derived_priorities = _derive_priorities_from_constraints(constraints, state)
        if state.get("life_profile") and state["life_profile"].get("attributes"):
            # Life profile built from transactions — safe to enrich with constraints
            state["life_profile"]["priorities"] = derived_priorities
            updated.append("priorities derived")
            _merge_constraints_to_profile(constraints, state, previous_constraints)
            updated.append("profile enriched")
        else:
            # No real life profile yet — store priorities for scoring only
            state["constraint_priorities"] = derived_priorities
            updated.append("priorities stored (no life profile yet)")
        # Update gaps based on which dimensions are now covered
        _update_gaps_from_constraints(constraints, state)

    # Direct priority override (legacy, still supported)
    if priorities is not None and constraints is None:
        if "life_profile" not in state or state["life_profile"] is None:
            state["life_profile"] = {"priorities": priorities}
        else:
            state["life_profile"]["priorities"] = priorities
        updated.append("priorities")

    # Trade-offs: store compromise relationships between constraints
    if tradeoffs is not None:
        state["tradeoffs"] = tradeoffs
        updated.append("tradeoffs")

    # Save the new constraints before asking the API Lambda to re-score. Previously the event ran
    # against the old DynamoDB state, then its old copy was read back over the new constraints.
    # That made preferences disappear precisely for participants who had already loaded suburbs.
    should_rescore = bool(state.get("suburbs") or state.get("properties"))
    sessions_table.put_item(
        Item={
            "session_id": session_id,
            "state": json.dumps(state),
            "ttl": int(__import__('time').time()) + 86400,
        }
    )

    # Re-score suburbs and properties using constraint engine (via API Lambda)
    if should_rescore:
        _invoke_event("rescore_constraints", session_id)
        # Re-read scored state
        try:
            resp = sessions_table.get_item(Key={"session_id": session_id})
            state = json.loads(resp["Item"]["state"]) if "Item" in resp else state
        except Exception:
            pass
        updated.append("re-scored via constraint engine")

    # Save back after a re-score as well, retaining the preference revision in the fresh state.
    sessions_table.put_item(
        Item={
            "session_id": session_id,
            "state": json.dumps(state),
            "ttl": int(__import__('time').time()) + 86400,
        }
    )

    return {"status": "updated", "updated": updated, "session_id": session_id}


def _derive_priorities_from_constraints(constraints, state):
    """Map constraint types/priorities to numeric priority weights for suburb scoring."""
    priorities = dict((state.get("life_profile") or {}).get("priorities") or {"schools": 50, "commute": 50, "nature": 50, "safety": 60, "cafes": 50, "community": 50})
    for c in constraints:
        boost = 95 if c.get("priority") == "must" else 80 if c.get("priority") == "important" else 60
        st = c.get("subtype", "")
        if st in ("school_proximity",):
            priorities["schools"] = max(priorities.get("schools", 50), boost)
        elif st in ("station_proximity", "work_arrangement"):
            value = c.get("value")
            if (
                st == "work_arrangement"
                and isinstance(value, dict)
                and value.get("mode") == "remote"
            ):
                priorities["commute"] = min(priorities.get("commute", 50), 30)
            else:
                priorities["commute"] = max(priorities.get("commute", 50), boost)
        elif st in ("garden", "activity_proximity"):
            priorities["nature"] = max(priorities.get("nature", 50), boost)
        elif st in ("parking", "noise"):
            priorities["safety"] = max(priorities.get("safety", 50), boost)
    return priorities


def _merge_constraints_to_profile(constraints, state, previous_constraints=None):
    """Inject conversation-sourced constraints into life_profile attributes and dream_brief.

    Only enriches an EXISTING life profile. Never creates one from scratch.
    """
    if not state.get("life_profile"):
        return
    attrs = state["life_profile"].get("attributes") or []
    # Remove previous conversation-sourced attributes
    attrs = [a for a in attrs if a.get("source") != "conversation"]
    for c in constraints:
        attrs.append({"label": c.get("label", ""), "icon": "💬", "source": "conversation", "quote": c.get("quote", ""), "for": c.get("for", "household")})
    state["life_profile"]["attributes"] = attrs
    # Build dream_brief from constraints
    brief = {"must_have": [], "important": [], "nice_to_have": []}
    for c in constraints:
        item = f"{c.get('label', '')}" + (f" ({c.get('for')})" if c.get("for") and c["for"] != "household" else "")
        bucket = {"must": "must_have", "important": "important", "nice_to_have": "nice_to_have"}.get(c.get("priority", "important"), "important")
        brief[bucket].append(item)
    # Merge with existing transaction-inferred brief items
    existing = state.get("dream_brief") or {}
    previous_items = {
        f"{c.get('label', '')}"
        + (f" ({c.get('for')})" if c.get("for") and c["for"] != "household" else "")
        for c in (previous_constraints or [])
    }
    for key in ("must_have", "important", "nice_to_have"):
        existing_items = [
            i
            for i in (existing.get(key) or [])
            if isinstance(i, str) and i not in previous_items
        ]
        brief[key] = brief[key] + [i for i in existing_items if i not in brief[key]]
    state["dream_brief"] = brief


def _update_gaps_from_constraints(constraints, state):
    """Check which dimensions are covered by constraints and resolve matching gaps."""
    dimensions_covered = set()
    for c in constraints:
        if c.get("for") and c["for"] not in ("household", "customer"):
            dimensions_covered.add("who")
        if c.get("type") == "temporal":
            dimensions_covered.add("when")
        if c.get("type") == "financial":
            dimensions_covered.add("budget")
        if c.get("type") == "spatial":
            dimensions_covered.add("where")
        if c.get("type") == "lifestyle":
            dimensions_covered.add("lifestyle")
    if state.get("affordability"):
        dimensions_covered.add("budget")
    # Resolve matching gaps
    gaps = state.get("gaps") or []
    dimension_gap_map = {"who": "household", "when": "timeline", "budget": "budget", "where": "location", "lifestyle": "lifestyle"}
    for gap in gaps:
        gap_cat = gap.get("category", "")
        for dim, cat_prefix in dimension_gap_map.items():
            if dim in dimensions_covered and cat_prefix in gap_cat.lower():
                gap["resolved"] = True
    state["gaps"] = gaps


# --- Agent-triggered journey tools ---
# These are thin proxies that invoke the API Lambda's event pipeline.
# All state mutation logic lives in events/ (single source of truth).

SESSIONS_TABLE = os.environ.get("SESSIONS_TABLE", "housing-ecosystem-sessions")
API_LAMBDA = os.environ.get("API_LAMBDA", "housing-ecosystem-api")

_lambda_client = None


def _get_lambda_client():
    global _lambda_client
    if not _lambda_client:
        _lambda_client = boto3.client("lambda", region_name=REGION)
    return _lambda_client


def _invoke_event(event_name, session_id):
    """Invoke the API Lambda's event pipeline. Returns the updated state."""
    client = _get_lambda_client()
    payload = json.dumps({
        "requestContext": {"http": {"method": "POST"}},
        "rawPath": "/simulate",
        "headers": {"cookie": f"he_session={session_id}"},
        "body": json.dumps({"event": event_name})
    })
    resp = client.invoke(FunctionName=API_LAMBDA, InvocationType="RequestResponse", Payload=payload.encode())
    status_code = resp.get("StatusCode", 0)
    resp_payload = json.loads(resp["Payload"].read()) if "Payload" in resp else {}
    if status_code != 200 or resp.get("FunctionError"):
        logger.error(json.dumps({"action": "invoke_event_failed", "event": event_name, "session_id": session_id, "status": status_code, "error": resp.get("FunctionError"), "response": str(resp_payload)[:200]}))
        return {"error": f"Event {event_name} failed: {resp.get('FunctionError', status_code)}"}

    # Read fresh state after event ran
    sessions_table = ddb.Table(SESSIONS_TABLE)
    try:
        item = sessions_table.get_item(Key={"session_id": session_id})
        state = json.loads(item["Item"]["state"]) if "Item" in item else {}
    except Exception as e:
        logger.error(json.dumps({"action": "invoke_event_state_read_failed", "event": event_name, "session_id": session_id, "error": str(e)}))
        return {"error": f"Failed to read state after {event_name}: {e}"}

    logger.info(json.dumps({"action": "invoke_event_success", "event": event_name, "session_id": session_id, "state_keys": list(state.keys())}))
    return state


def _connected_figures(state):
    affordability = state.get("affordability") or {}
    return {
        "status": "connected",
        "readiness_score": (state.get("readiness") or {}).get("score"),
        "income": affordability.get("income"),
        "savings": affordability.get("savings"),
        "max_property": affordability.get("max_property"),
        "borrowing_power": affordability.get("borrowing_power"),
    }


def tool_connect_open_banking(params):
    """Connect bank accounts - but only once the customer has clicked Allow.

    WHY: consent is recorded by POST /consent (api/services/consent.py), which only the chat's
    Allow button and Journey's consent modal call. Without that grant this tool connects nothing:
    it marks the session as waiting for consent, which is what makes the chat show the buttons,
    and tells the agent so. Nothing the model writes can stand in for the click.
    """
    session_id = params.get("session_id")
    if not session_id:
        return {"error": "session_id is required"}

    sessions_table = ddb.Table(SESSIONS_TABLE)
    try:
        resp = sessions_table.get_item(Key={"session_id": session_id})
        current = json.loads(resp["Item"]["state"]) if "Item" in resp else {}
    except Exception:
        current = {}
    if current.get("affordability") and current.get("readiness"):
        return _connected_figures(current)  # connected already, by a click elsewhere
    if not (current.get("consent") or {}).get("open_banking", {}).get("granted_at"):
        # Through the API Lambda, never a put_item here: right after Reset the session has no item,
        # and writing {"pending_consent"} alone left a state with no "journey" that broke every
        # later event. get_state() on that side supplies the defaults.
        _invoke_event("request_consent", session_id)
        logger.info(json.dumps({"action": "consent_required", "scope": "open_banking", "session_id": session_id}))
        return {
            "status": "consent_required",
            "message": "NOT connected - do not say or imply that you are. The customer must click Allow on"
            " the consent card now shown in the chat. Tell them that in one sentence; do not ask them to type yes.",
        }

    state = _invoke_event("connect_open_banking", session_id)
    if "error" in state:
        return state
    affordability = state.get("affordability")
    readiness = state.get("readiness")
    if not affordability or not readiness:
        logger.error(json.dumps({"action": "tool_state_not_written", "tool": "connect_open_banking", "session_id": session_id, "has_affordability": affordability is not None, "has_readiness": readiness is not None}))
        return {"error": "connect_open_banking ran but state was not populated. Check API Lambda logs."}
    return _connected_figures(state)


def tool_build_life_profile(params):
    """Analyse spending patterns. Invokes the full event pipeline."""
    session_id = params.get("session_id")
    if not session_id:
        return {"error": "session_id is required"}
    state = _invoke_event("generate_life_profile", session_id)
    lp = state.get("life_profile", {})
    attrs = [a["label"] for a in lp.get("attributes", [])[:5]]
    return {
        "status": "built",
        "life_stage": lp.get("life_stage", "unknown"),
        "attributes": attrs,
        "total_attributes": len(lp.get("attributes", [])),
    }


def tool_pull_suburb_data(params):
    """Load and score suburbs. Invokes the full event pipeline."""
    session_id = params.get("session_id")
    if not session_id:
        return {"error": "session_id is required"}
    state = _invoke_event("pull_suburb_data", session_id)
    # The pipeline writes its output to scored_suburbs, exactly as pull_properties writes
    # scored_properties. Reading "suburbs" finds nothing, so the agent reports no areas at all
    # even though twenty were just scored.
    suburbs = state.get("scored_suburbs") or state.get("suburbs") or []
    top_5 = [{"name": s["name"], "match": s.get("overall_match", 0)} for s in suburbs[:5]]
    return {"status": "scored", "total_suburbs": len(suburbs), "top_5": top_5}


def tool_pull_properties(params):
    """Fetch property listings. Invokes the full event pipeline. Returns top 5 with details."""
    session_id = params.get("session_id")
    if not session_id:
        return {"error": "session_id is required"}
    state = _invoke_event("pull_properties", session_id)
    if "error" in state:
        return state
    scored = state.get("scored_properties", [])
    if not scored:
        return {"status": "loaded", "total_properties": 0, "top_5": []}

    # Join top 5 with base data for agent to cite
    region = state.get("region", "uk")
    listings_table = ddb.Table(LISTINGS_TABLE)
    from boto3.dynamodb.conditions import Attr
    resp = listings_table.scan(FilterExpression=Attr("region").eq(region))
    base_map = {p["listing_id"]: p for p in resp.get("Items", [])}

    top_5 = []
    for s in scored[:5]:
        base = base_map.get(s["listing_id"], {})
        top_5.append({
            # The id is what get_walk_times (and get_property_valuation) take as property_id.
            # Without it the agent has to invent one, and the lookup fails.
            "id": s["listing_id"],
            "address": base.get("address", "Unknown"),
            "price": int(base.get("price", 0)),
            "bedrooms": int(base.get("bedrooms", 0)),
            "type": base.get("type", ""),
            "match_score": s["match_score"],
            "match_reasons": s.get("match_reasons", []),
        })
    # Detect conflicts: if top 5 all below 80%, identify fighting constraints
    conflict = None
    if top_5 and all(p["match_score"] < 80 for p in top_5):
        constraints = state.get("constraints", [])
        if len(constraints) >= 2:
            # Find which constraints score worst across top properties
            from collections import Counter
            weak = Counter()
            for s in scored[:5]:
                base = base_map.get(s["listing_id"], {})
                for c in constraints:
                    from events.constraints import _evaluate_constraint_property
                    result = _evaluate_constraint_property(c, base)
                    if result["status"] == "unmet":
                        weak[c.get("id", c.get("label", ""))] += 1
            if len(weak) >= 2:
                top_conflicts = weak.most_common(2)
                conflict = {"fighting": [c[0] for c in top_conflicts], "best_score": top_5[0]["match_score"]}

    return {"status": "loaded", "total_properties": len(scored), "top_5": top_5, "conflict": conflict}


def tool_get_walk_times(params):
    """Return walking times from a property to its nearest school and station.

    Use this tool for questions about walking distance, proximity, or whether a school or
    station is close enough to a specific property. Destinations are kinds ("school" and
    "station"), not arbitrary addresses, because the listing data contains pre-computed times.
    """
    property_id = params.get("property_id")
    if not property_id:
        return {"error": "property_id is required"}

    destinations = params.get("destinations", ["school", "station"])
    if isinstance(destinations, str):
        destinations = [destinations]
    if not isinstance(destinations, list):
        return {"error": "destinations must be a list containing school and/or station"}

    destination_fields = {
        "school": "nearest_school",
        "station": "nearest_station",
    }
    unknown = [destination for destination in destinations if destination not in destination_fields]
    if unknown:
        return {"error": f"unsupported destination: {unknown[0]}"}

    try:
        threshold_mins = int(params.get("threshold_mins", 15))
    except (TypeError, ValueError):
        return {"error": "threshold_mins must be an integer"}
    if threshold_mins < 0:
        return {"error": "threshold_mins must be non-negative"}

    table = ddb.Table(LISTINGS_TABLE)
    try:
        listing = table.get_item(Key={"listing_id": property_id}).get("Item")
    except Exception as exc:
        logger.warning(
            json.dumps(
                {
                    "action": "walk_times_lookup_failed",
                    "property_id": property_id,
                    "error": str(exc),
                }
            )
        )
        return {"error": f"unable to load property: {property_id}"}

    if not listing:
        return {"error": f"property not found: {property_id}"}

    walk_times = []
    for destination in destinations:
        proximity = listing.get(destination_fields[destination])
        if not proximity or proximity.get("walk_mins") is None:
            return {"error": f"{destination} walking time unavailable for property: {property_id}"}

        try:
            walk_mins = int(proximity["walk_mins"])
        except (TypeError, ValueError):
            return {"error": f"invalid {destination} walking time for property: {property_id}"}

        walk_times.append(
            {
                "destination": destination,
                "name": proximity.get("name", destination.title()),
                "walk_mins": walk_mins,
                "walkable": walk_mins <= threshold_mins,
            }
        )

    return {
        "property_id": property_id,
        "threshold_mins": threshold_mins,
        "walk_times": walk_times,
        "source": "Walk Score MCP",
    }
