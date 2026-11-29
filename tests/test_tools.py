"""Regression tests for the MCP partner tool behind Module 2's Gateway target.

`tool_get_walk_times` in backend/mcp_server/index.py ships implemented: Module 2 has participants
register its Gateway target and write the description the model reads, not the Python. These tests
pin the Lambda side of that contract (the return shape, the threshold semantics, the error shape, and
the tools-dict registration that makes the tool reachable at all), so they pass from the start.

Expected values are read out of data/uk_listings.json rather than hardcoded, so a reseed of the
fixture data surfaces as a failure here instead of drifting silently.

No model is involved in Module 2, so nothing below asserts on model output.
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

DATA_DIR = Path(__file__).parent.parent / "data"

sys.path.insert(0, str(Path(__file__).parent.parent / "backend" / "mcp_server"))

# --- Mock boto3 before importing index: it builds its DynamoDB resource at module scope ---
mock_ddb_resource = MagicMock()
mock_table = MagicMock()
mock_ddb_resource.Table.return_value = mock_table

with patch.dict(os.environ, {"AWS_REGION": "us-east-1", "LISTINGS_TABLE": "test-listings"}):
    with patch("boto3.resource", return_value=mock_ddb_resource):
        import index


UK_LISTINGS = json.loads((DATA_DIR / "uk_listings.json").read_text())

# Pick a listing whose two walk times straddle the 15-minute default — school beyond it, station
# inside it — so a single assertion covers both sides of `walkable`.
_STRADDLERS = [
    p
    for p in UK_LISTINGS
    if p.get("nearest_school", {}).get("walk_mins", 0) > 15 and p.get("nearest_station", {}).get("walk_mins", 99) < 15
]
assert _STRADDLERS, "data/uk_listings.json has no listing whose school and station walk times straddle 15 minutes"

STRADDLING = _STRADDLERS[0]
PROPERTY_ID = STRADDLING["listing_id"]
SCHOOL = STRADDLING["nearest_school"]
STATION = STRADDLING["nearest_station"]


def _mock_listings(region="uk"):
    """Serve data/uk_listings.json through the mocked table.

    Both access patterns already in index.py are supported — `scan` (as
    tool_search_property_listings does) and `get_item` keyed by listing_id — so the solution may
    use either without this test caring which.
    """
    listings = [p for p in UK_LISTINGS if p.get("region") == region]

    def scan_side_effect(**kwargs):
        return {"Items": listings}

    def get_item_side_effect(**kwargs):
        wanted = kwargs.get("Key", {}).get("listing_id")
        for p in listings:
            if p["listing_id"] == wanted:
                return {"Item": p}
        return {}

    mock_table.scan.side_effect = scan_side_effect
    mock_table.get_item.side_effect = get_item_side_effect
    return listings


def _by_destination(result):
    """Index a result's walk_times[] by destination kind."""
    return {entry["destination"]: entry for entry in result["walk_times"]}


def test_get_walk_times():
    """The headline case: the full return contract for both destination kinds."""
    _mock_listings()

    result = index.tool_get_walk_times({"property_id": PROPERTY_ID, "destinations": ["school", "station"]})

    assert "error" not in result, result
    assert result["property_id"] == PROPERTY_ID
    assert result["threshold_mins"] == 15
    assert isinstance(result["source"], str) and result["source"], "name the partner the data came from"

    by_dest = _by_destination(result)
    assert set(by_dest) == {"school", "station"}

    assert by_dest["school"]["name"] == SCHOOL["name"]
    assert by_dest["school"]["walk_mins"] == SCHOOL["walk_mins"]
    assert by_dest["school"]["walkable"] is False

    assert by_dest["station"]["name"] == STATION["name"]
    assert by_dest["station"]["walk_mins"] == STATION["walk_mins"]
    assert by_dest["station"]["walkable"] is True


def test_get_walk_times_threshold():
    """`walkable` is derived from threshold_mins, not baked in. The boundary is inclusive."""
    _mock_listings()

    at_school_distance = index.tool_get_walk_times({"property_id": PROPERTY_ID, "threshold_mins": SCHOOL["walk_mins"]})
    assert at_school_distance["threshold_mins"] == SCHOOL["walk_mins"]
    assert (
        _by_destination(at_school_distance)["school"]["walkable"] is True
    ), "a destination exactly at the threshold is walkable - compare with <=, not <"

    below_station_distance = index.tool_get_walk_times(
        {"property_id": PROPERTY_ID, "threshold_mins": STATION["walk_mins"] - 1}
    )
    by_dest = _by_destination(below_station_distance)
    assert by_dest["station"]["walkable"] is False
    assert by_dest["school"]["walkable"] is False


def test_get_walk_times_defaults():
    """Only property_id is required. The agent calls this without the optional arguments."""
    _mock_listings()

    result = index.tool_get_walk_times({"property_id": PROPERTY_ID})

    assert result["threshold_mins"] == 15, "threshold_mins defaults to 15"
    assert set(_by_destination(result)) == {"school", "station"}, "destinations defaults to both kinds"


def test_get_walk_times_missing_property():
    """Bad input returns an error dict. It never raises — the Gateway cannot read an exception."""
    _mock_listings()

    unknown = index.tool_get_walk_times({"property_id": "UK-000-NOT-A-LISTING"})
    assert isinstance(unknown, dict)
    assert "error" in unknown, "an unknown property_id returns {'error': ...}, like tool_update_session"

    omitted = index.tool_get_walk_times({})
    assert isinstance(omitted, dict)
    assert "error" in omitted
    assert "property_id" in omitted["error"], "say which argument was missing"


def test_get_walk_times_registered():
    """The tool is reachable through index.handler, not merely defined in the module.

    This is the step the stub docstring does not mention. `get_walk_times` is absent from the
    `tools` dict, so a perfectly correct handler is still unreachable through both callers — the
    Gateway path and the Simulate path — until it is registered.
    """
    _mock_listings()

    result = index.handler({"tool_name": "get_walk_times", "input": {"property_id": PROPERTY_ID}}, None)

    assert not str(result.get("error", "")).startswith("Unknown tool"), (
        "get_walk_times is missing from the tools dict in index.handler - implementing the "
        "function is not enough to make it callable"
    )
    assert _by_destination(result)["school"]["walk_mins"] == SCHOOL["walk_mins"]


def test_get_walk_times_description():
    """The docstring is the description this suite can grade.

    Two descriptions exist and they serve different readers. This one is for the next engineer who
    opens the file. The one a model reads when deciding whether to call the tool lives in
    mcp_server/targets/get_walk_times.json, because Gateway advertises the schema it was registered
    with and never introspects the Lambda. No test can reach across that boundary, which is why the
    registration step has you carry this text over by hand.

    So passing here means the description is worth registering - not that the model has seen it.
    """
    _mock_listings()

    # A description only matters for a tool that runs, so exercise it first.
    index.tool_get_walk_times({"property_id": PROPERTY_ID})

    doc = (index.tool_get_walk_times.__doc__ or "").strip()
    assert doc, "the tool needs a description - it is the text you register with the Gateway target"

    lowered = doc.lower()
    assert "walk" in lowered, "say that this is about walking"
    assert any(
        word in lowered for word in ("minute", "mins", "proximity", "distance", "close")
    ), "say what it measures, so a model asked 'is it close enough?' picks this tool"

    for marker in ("todo", "module 2.2", "notimplementederror"):
        assert marker not in lowered, f"exercise scaffolding left in the description: {marker!r}"

    other = (index.tool_search_property_listings.__doc__ or "").strip().lower()
    assert lowered != other
    assert lowered.splitlines()[0] != other.splitlines()[0], (
        "the summary line must distinguish this tool from search_property_listings, or the model "
        "has no basis to choose between them"
    )


# --- Not an exercise: guards the valuation tool Module 2.4 swaps providers on ---


def test_workshop_domuval_example_uses_the_seeded_uk_001_price():
    """The participant's copy block names UK-001 and its £205,000 asking price."""
    _mock_listings()
    listing = next(p for p in UK_LISTINGS if p["listing_id"] == "UK-001")
    assert listing["price"] == 205000
    result = index.handler({"tool_name": "get_property_valuation", "input": {"property_id": "UK-001"}}, None)
    assert result["valuation"] == 200900
    assert result["source"] == "Domuval AVM"
    assert result["confidence"] == "High"


def test_get_property_valuation_honours_property_id():
    """The registered schema and the handler must agree on the parameter name.

    scripts/deploy.sh registers the `valuation` target with `{"property_id": ...}`, so the agent
    path sends property_id. The handler used to read only `price`, silently valuing every property
    at the 300000 fallback — a wrong answer rather than an error, which is why it went unnoticed.
    Module 2.4 re-points this target at a second provider, and that demo is meaningless if the
    number never reflected the property.
    """
    _mock_listings()
    listing = next(p for p in UK_LISTINGS if p.get("region") == "uk")

    by_id = index.tool_get_property_valuation({"property_id": listing["listing_id"]})
    assert "error" not in by_id, by_id
    assert by_id["valuation"] == int(listing["price"] * 0.98), "valuation must derive from the listing's own price"

    # The simulate path in workflows/ecosystem.py passes price directly. It must keep working.
    assert index.tool_get_property_valuation({"price": 500000})["valuation"] == 490000

    unknown = index.tool_get_property_valuation({"property_id": "UK-000-NOT-A-LISTING"})
    assert "error" in unknown, "an unknown property_id must error, not fall back to a default valuation"


# --- Not an exercise: the portal must stop answering the question get_walk_times answers ---


def test_search_listings_names_places_without_walk_times():
    """The portal names the nearest school and station but withholds how long the walk is.

    This is what makes Module 2 visible. If search_property_listings kept returning walk_mins, a
    model asked "which of these is walkable to the school?" would read the minutes straight off
    the listings payload and do the arithmetic itself — so the participant's new tool would change
    nothing observable. Withholding it here is what creates the before/after.

    The listings TABLE still stores walk_mins. Only this tool's response drops it, which is why
    the scoring engine and the Discover cards (both fed by a direct DynamoDB scan) are unaffected.
    """
    _mock_listings()

    result = index.tool_search_property_listings({"region": "uk", "count": 5})
    listings = result["listings"] if isinstance(result, dict) else result
    assert listings, "expected some uk listings"

    for item in listings:
        for field in ("nearest_school", "nearest_station"):
            place = item.get(field)
            if place is None:
                continue
            assert "name" in place, f"{field} must still name the place"
            assert "walk_mins" not in place, (
                f"{field} still carries walk_mins — the portal has no routing capability, and "
                "leaving it here means get_walk_times adds nothing a model can notice"
            )


def test_search_listings_does_not_advertise_walk_filters():
    """Filtering by walk time cannot work without walk times, so it must not be offered.

    The Gateway never advertised max_school_walk / max_station_walk anyway (scripts/deploy.sh
    registers only max_price, region and count), so nothing loses a capability it could reach.
    """
    doc = (index.tool_search_property_listings.__doc__ or "").lower()
    assert "max_school_walk" not in doc
    assert "max_station_walk" not in doc


def test_open_banking_data_includes_the_customers_transactions():
    """Dream and PFM read result["transactions"] from this tool. Before 2026-10-05 it never had the
    key - transactions live in their own table - so both specialists always counted zero and told
    Sarah she had no transaction history."""
    profile = {"ob_data": {"readiness": {"score": 95}, "affordability": {"max_property": 321700}}}
    transactions = [{"merchant": "Costa", "amount": -3.4}, {"merchant": "Tesco", "amount": -42.1}]

    # The profiles and transactions tables share one mock here, so one item carries both fields.
    def get_item(Key):
        return {"Item": {"profile_id": Key["profile_id"], "data": json.dumps(profile), "transactions": json.dumps(transactions)}}

    with patch.object(mock_table, "get_item", side_effect=get_item):
        result = index.tool_get_open_banking_data({"profile_id": "sarah"})

    assert result["readiness"] == {"score": 95}
    assert result["transactions"] == transactions


def test_open_banking_data_without_transactions_still_returns_the_profile():
    """A missing transactions row must not cost the caller its readiness and affordability."""
    profile = {"ob_data": {"readiness": {"score": 95}}}
    with patch.object(index, "_load_transactions", return_value=[]), patch.object(
        index, "_load_profile", return_value=profile
    ):
        result = index.tool_get_open_banking_data({"profile_id": "sarah"})
    assert result == {"readiness": {"score": 95}, "transactions": []}
