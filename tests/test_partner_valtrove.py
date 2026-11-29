"""Tests for the Valtrove partner Lambda — the second valuation provider.

Module 2's swap-partner exercise re-points the Gateway's `valuation` target at this function, and
the exercise only teaches anything if the answer genuinely differs from Domuval's. So what is
pinned here is the ways it differs: it can value above asking, its confidence varies with the
comparable count, and it says when it had to widen the selection.

Expected values are computed from data/uk_listings.json rather than hardcoded, so a reseed of the
fixture data surfaces as a failure here instead of drifting silently.

The module is imported as `valtrove_index`, not `index`. backend/mcp_server/index.py has the same
filename, and tests/test_tools.py imports that one as `index` — importing both under the same name
in one pytest session gives whichever suite runs second the wrong module.
"""

import importlib.util
import json
import os
import statistics
from pathlib import Path
from unittest.mock import MagicMock, patch

DATA_DIR = Path(__file__).parent.parent / "data"
MODULE_PATH = Path(__file__).parent.parent / "backend" / "partner_valtrove" / "index.py"

UK_LISTINGS = json.loads((DATA_DIR / "uk_listings.json").read_text())


def _load_module():
    """Import backend/partner_valtrove/index.py with boto3 stubbed at module scope."""
    spec = importlib.util.spec_from_file_location("valtrove_index", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, {"AWS_REGION": "us-east-1", "LISTINGS_TABLE": "test-listings"}):
        with patch("boto3.resource", return_value=MagicMock()):
            spec.loader.exec_module(module)
    return module


valtrove = _load_module()


def _table_for(listings):
    """A DynamoDB Table double: get_item by listing_id, scan returns the whole seeded region."""
    by_id = {item["listing_id"]: item for item in listings}
    table = MagicMock()
    table.get_item.side_effect = lambda Key: ({"Item": by_id[Key["listing_id"]]} if Key["listing_id"] in by_id else {})
    table.scan.return_value = {"Items": listings}
    return table


def _valuation_for(listing_id, listings=None):
    listings = listings if listings is not None else UK_LISTINGS
    with patch.object(valtrove.ddb, "Table", return_value=_table_for(listings)):
        return valtrove.tool_get_property_valuation({"property_id": listing_id})


def _bucket(subject):
    """The comparables the tight pass should find: same type, same bedroom count, not itself."""
    return [
        listing
        for listing in UK_LISTINGS
        if listing["listing_id"] != subject["listing_id"]
        and listing["type"] == subject["type"]
        and listing["bedrooms"] == subject["bedrooms"]
    ]


# A listing with enough same-type, same-bedroom neighbours to avoid the widening path.
WELL_COMPED = next(s for s in UK_LISTINGS if len(_bucket(s)) >= valtrove.MIN_COMPARABLES)
# A listing whose type/bedroom combination is close to unique, forcing the wider pass.
THINLY_COMPED = next(s for s in UK_LISTINGS if len(_bucket(s)) < valtrove.MIN_COMPARABLES)


def test_returns_the_valtrove_contract():
    result = _valuation_for(WELL_COMPED["listing_id"])
    assert set(result) == {"valuation", "confidence", "source", "basis", "comparables_used", "radius_km"}
    # The source string is what the property card shows and what proves the swap landed.
    assert result["source"] == "Valtrove AVM"


def test_workshop_swap_example_matches_the_seeded_uk_001_comparables():
    """Pin the facts participants compare, independently of the model's phrasing."""
    context = MagicMock()
    context.client_context.custom = {"bedrockAgentCoreToolName": "valuation___get_property_valuation"}
    with patch.object(valtrove.ddb, "Table", return_value=_table_for(UK_LISTINGS)):
        result = valtrove.handler({"property_id": "UK-001"}, context)
    assert result["valuation"] == 230500
    assert result["source"] == "Valtrove AVM"
    assert result["confidence"] == "Medium"
    assert result["comparables_used"] == 7
    assert result["radius_km"] == 3


def test_valuation_is_the_asking_price_blended_with_the_comparable_median():
    comparables = _bucket(WELL_COMPED)
    expected_median = statistics.median(sorted(c["price"] for c in comparables))
    result = _valuation_for(WELL_COMPED["listing_id"])

    # The age adjustment is capped at +/-6%, so the blend brackets the answer either side of it.
    weight = valtrove.COMPARABLES_WEIGHT
    asking = WELL_COMPED["price"] * (1 - weight)
    low = asking + expected_median * 0.94 * weight
    high = asking + expected_median * 1.06 * weight
    assert low - 500 <= result["valuation"] <= high + 500
    assert result["comparables_used"] == len(comparables)


def test_it_disagrees_with_domuval_on_direction_somewhere_in_the_set():
    """The visible half of the swap: Domuval is always 2% under asking, Valtrove is not.

    A provider that also landed under asking on every property would make the exercise look like
    nothing happened, so this asserts the seeded data produces both directions.
    """
    directions = set()
    for subject in UK_LISTINGS[:40]:
        result = _valuation_for(subject["listing_id"])
        directions.add(result["valuation"] > subject["price"])
    assert directions == {True, False}


def test_confidence_tracks_the_comparable_count():
    well = _valuation_for(WELL_COMPED["listing_id"])
    assert well["confidence"] in {"High", "Medium"}

    # Two comparables is below MIN_COMPARABLES even after widening, so confidence must drop.
    subject = dict(UK_LISTINGS[0])
    sparse = [subject] + [dict(subject, listing_id=f"X-{i}", price=subject["price"] + i * 1000) for i in range(2)]
    assert _valuation_for(subject["listing_id"], sparse)["confidence"] == "Low"


def test_widening_is_reported_and_caps_confidence():
    result = _valuation_for(THINLY_COMPED["listing_id"])
    assert "relaxed" in result["basis"]
    assert result["radius_km"] == valtrove.WIDE_RADIUS_KM
    # A widened pass finds MORE comparables but less similar ones — it must not read as High.
    assert result["confidence"] != "High"


def test_no_comparables_reports_insufficient_data_rather_than_a_number():
    lone = dict(UK_LISTINGS[0])
    result = _valuation_for(lone["listing_id"], [lone])
    assert result["valuation"] is None
    assert result["confidence"] == "Insufficient data"


def test_missing_and_unknown_property_ids_are_errors():
    assert "error" in _valuation_for(None)
    assert "error" in _valuation_for("NOPE-999")


def test_handler_rejects_tools_this_partner_does_not_serve():
    context = MagicMock()
    context.client_context.custom = {"bedrockAgentCoreToolName": "valuation___get_walk_times"}
    result = valtrove.handler({}, context)
    assert "error" in result
    assert result["available"] == ["get_property_valuation"]


def test_handler_reads_the_namespaced_tool_name_the_gateway_sends():
    context = MagicMock()
    context.client_context.custom = {"bedrockAgentCoreToolName": "valuation___get_property_valuation"}
    with patch.object(valtrove.ddb, "Table", return_value=_table_for(UK_LISTINGS)):
        result = valtrove.handler({"property_id": WELL_COMPED["listing_id"]}, context)
    assert result["source"] == "Valtrove AVM"
