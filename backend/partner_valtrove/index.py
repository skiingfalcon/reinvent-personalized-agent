"""Valtrove partner Lambda — a SECOND valuation provider, behind its own function.

WHY THIS EXISTS SEPARATELY FROM mcp_server/:
  Module 2's swap-partner exercise re-points the Gateway's `valuation` target at a new
  provider. If both target configurations resolve to the same Lambda, the only thing that
  can change is the advertised description — the response body is identical, and the
  participant has to take the lesson on faith. This function makes the swap real: the
  Gateway routes `get_property_valuation` here instead, and the figure, the confidence and
  the source all change, while the tool name and input schema stay byte-for-byte identical.

  That is the honest shape of a partner swap. Two providers, two endpoints, one contract.

WHAT MAKES IT DIFFERENT FROM DOMUVAL:
  mcp_server's Domuval mock is a desktop AVM: it anchors on the asking price and shaves
  2%, so it never disagrees with the seller by much and never varies in confidence.

  Valtrove here is a comparables model. It pulls every listing in the same region, selects
  comparables by property type and bedroom count, and moves the valuation off their median.
  Consequences the participant can see on screen:
    - the figure can land ABOVE asking, which the Domuval mock can never do
    - confidence varies per property, because it is a function of how many comparables
      were found, not a constant
    - thinly-comped properties fall back to a wider selection, and say so

  It is not a pure comparables model — see COMPARABLES_WEIGHT for why the seeded data does
  not permit one.

CALLERS:
  Only AgentCore Gateway, which invokes a target Lambda with the tool arguments as the
  event and the namespaced tool name in client_context.custom.bedrockAgentCoreToolName.
  Direct invokes are supported too (tool_name in the event) purely so the function can be
  exercised from a terminal while debugging.
"""
import json
import logging
import os
import statistics

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REGION = os.environ.get("AWS_REGION", "us-east-1")
LISTINGS_TABLE = os.environ.get("LISTINGS_TABLE", "housing-ecosystem-listings")

ddb = boto3.resource("dynamodb", region_name=REGION)

# Radii are cosmetic — there are no coordinates in the listing data. They label the two
# comparable-selection passes so the basis string reads like a real AVM's, and so the
# widening is visible rather than silent.
TIGHT_RADIUS_KM = 3
WIDE_RADIUS_KM = 8
MIN_COMPARABLES = 4

# How much of the valuation the comparables carry. The rest is the asking price.
#
# A real AVM would be 100% comparables. This one cannot be, because the seeded listing data
# has no internal price consistency: within a single (type, bedrooms) bucket UK prices span
# 175k to 351k, so a pure comparables median disagrees with individual asking prices by up to
# 38%. On screen that reads as a broken tool rather than as a second opinion. At 0.30 the
# spread across all 153 UK listings is -15% to +22%, roughly half above asking and half below
# — which is what a second valuation provider actually looks like. Raising this makes the
# comparables louder and the numbers less credible; that trade is the only reason for the
# constant, so it is not a knob worth turning without re-checking the spread.
COMPARABLES_WEIGHT = 0.30


def handler(event, context):
    """Gateway invokes this with tool arguments in the event, tool name in the context."""
    tool_name = ""
    try:
        client_context = getattr(context, "client_context", None)
        custom = getattr(client_context, "custom", None) or {}
        raw = custom.get("bedrockAgentCoreToolName", "") if isinstance(custom, dict) else ""
        # Gateway namespaces the tool as ${target_name}___${tool_name}.
        tool_name = raw.split("___", 1)[1] if "___" in raw else raw
    except Exception:
        pass
    if not tool_name:
        tool_name = event.get("tool_name") or event.get("name", "")

    tool_input = {k: v for k, v in event.items() if k not in ("tool_name", "name")}
    logger.info(json.dumps({
        "action": "valtrove_invoke",
        "tool_name": tool_name,
        "input_keys": sorted(tool_input.keys()),
        # Proves the Gateway called this and not a curl: only the Gateway sets client_context.
        "context_custom": str(getattr(getattr(context, "client_context", None), "custom", None))[:300],
    }))

    if tool_name != "get_property_valuation":
        return {"error": f"Unknown tool: {tool_name}", "available": ["get_property_valuation"]}

    return tool_get_property_valuation(tool_input)


def tool_get_property_valuation(params: dict) -> dict:
    """Valtrove AVM: move the valuation off regional comparables rather than off asking alone."""
    property_id = params.get("property_id")
    if not property_id:
        return {"error": "property_id is required"}

    table = ddb.Table(LISTINGS_TABLE)
    try:
        subject = table.get_item(Key={"listing_id": property_id}).get("Item")
    except Exception as exc:
        logger.warning(json.dumps({"action": "subject_lookup_failed", "property_id": property_id, "error": str(exc)}))
        return {"error": f"unable to load property: {property_id}"}
    if not subject:
        return {"error": f"property not found: {property_id}"}

    comparables, radius_km, widened = _select_comparables(subject, table)
    if not comparables:
        # No comparables at all is a real AVM outcome, not an error. Say so rather than
        # inventing a number, and let the caller decide what to display.
        return {
            "valuation": None,
            "confidence": "Insufficient data",
            "source": "Valtrove AVM",
            "basis": "No comparable sales found in this region",
            "comparables_used": 0,
            "radius_km": WIDE_RADIUS_KM,
        }

    prices = sorted(int(c["price"]) for c in comparables)
    comparable_value = statistics.median(prices) * _age_adjustment(subject, comparables)
    blended = int(subject["price"]) * (1 - COMPARABLES_WEIGHT) + comparable_value * COMPARABLES_WEIGHT
    valuation = int(round(blended / 500.0) * 500)  # AVMs quote to the nearest 500

    # Thresholds set against the seeded data, where a (type, bedrooms) bucket holds 1 to 9
    # listings: at 8 the workshop's property set produces a genuine mix of High, Medium and
    # Low rather than one value on every card, which is the whole point of showing confidence.
    #
    # Capped at Medium once the selection widened. A widened pass returns far MORE comparables
    # — dropping the type match can take the count from 3 to 57 — but they are less like the
    # subject, which is the reason it widened at all. Counting them as High would report the
    # thinnest markets as the most certain.
    confidence = "High" if len(prices) >= 8 else "Medium" if len(prices) >= MIN_COMPARABLES else "Low"
    if widened and confidence == "High":
        confidence = "Medium"
    scope = f"{len(prices)} comparable{'s' if len(prices) != 1 else ''} within {radius_km} km"
    # Say why it widened, not just that it did. A widened pass reports a much larger count, so
    # "98 comparables, widened" reads as a contradiction unless the cause is stated.
    basis = f"{scope}, type match relaxed - few direct matches" if widened else scope

    return {
        "valuation": valuation,
        "confidence": confidence,
        "source": "Valtrove AVM",
        "basis": basis,
        "comparables_used": len(prices),
        "radius_km": radius_km,
    }


def _select_comparables(subject: dict, table) -> tuple:
    """Comparables in the subject's region: exact type and bedroom match first, then wider.

    Returns (comparables, radius_km, widened). The second pass is what the Valtrove target
    description means by "a wider comparables radius" — it drops the property-type match and
    allows a bedroom either side, so a one-off type (a converted barn, say) still gets valued
    instead of returning nothing.
    """
    from boto3.dynamodb.conditions import Attr

    region = subject.get("region", "uk")
    resp = table.scan(FilterExpression=Attr("region").eq(region))
    pool = [
        item for item in resp.get("Items", [])
        if item.get("listing_id") != subject.get("listing_id") and item.get("price")
    ]

    beds = int(subject.get("bedrooms", 0))
    tight = [c for c in pool if c.get("type") == subject.get("type") and int(c.get("bedrooms", 0)) == beds]
    if len(tight) >= MIN_COMPARABLES:
        return tight, TIGHT_RADIUS_KM, False

    wide = [c for c in pool if abs(int(c.get("bedrooms", 0)) - beds) <= 1]
    return wide, WIDE_RADIUS_KM, True


def _age_adjustment(subject: dict, comparables: list) -> float:
    """Nudge the median for how much newer or older the subject is than its comparables.

    Capped at ±6%: build year is a weak signal on its own, and an uncapped adjustment on a
    small sample produces figures that embarrass the model rather than inform the buyer.
    """
    years = [int(c["build_year"]) for c in comparables if c.get("build_year")]
    subject_year = subject.get("build_year")
    if not years or not subject_year:
        return 1.0
    delta_years = int(subject_year) - statistics.median(years)
    return 1.0 + max(-0.06, min(0.06, delta_years * 0.0015))
