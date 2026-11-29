"""Specification tests for the Property specialist participants author.

The Property agent cannot be invoked end to end in unit tests: without Strands, the fallback
runtime deliberately raises. These tests therefore pin the structure the orchestrator depends
on - prompt scope, collector-based tools, upstream context, and the structured return contract.
No assertion depends on model output.
"""

import inspect
import json
import os
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, patch

DATA_DIR = Path(__file__).parent.parent / "data"

sys.path.insert(0, str(Path(__file__).parent.parent / "backend" / "api"))

# Mock boto3 before importing the agents: config.py creates its DynamoDB resource at import time.
mock_ddb_resource = MagicMock()
mock_ddb_resource.Table.return_value = MagicMock()

with patch.dict(os.environ, {"AWS_REGION": "us-east-1", "STATE_TABLE": "test-sessions"}):
    with patch("boto3.resource", return_value=mock_ddb_resource):
        import agents.property_agent as property_module
        from agents.discover_agent import discover_agent
        from intelligence.scoring_engine import score_properties as engine_score_properties


UK_LISTINGS = json.loads((DATA_DIR / "uk_listings.json").read_text())
SARAH_PROFILE = json.loads((DATA_DIR / "personas" / "sarah" / "profile.json").read_text())
SARAH_BUDGET = SARAH_PROFILE["ob_data"]["affordability"]["max_property"]
SARAH_CONSTRAINTS = [
    {
        "id": "budget-sarah",
        "type": "financial",
        "subtype": "budget",
        "for": "Sarah",
        "label": "Within Sarah's verified budget",
        "value": {"max_price": SARAH_BUDGET},
        "priority": "must",
        "source": "open_banking",
    }
]


def _produced_tools(collected=None):
    """Instantiate the collector-bound tools and index them by their public names."""
    collected = collected if collected is not None else {}
    tools = [factory(collected) for factory in property_module.PROPERTY_TOOLS]
    return {tool.__name__: tool for tool in tools}


def test_property_prompt_scoped():
    """The prompt owns individual-home ranking and explicitly rejects adjacent jobs."""
    prompt = (property_module.PROPERTY_PROMPT or "").strip()
    assert prompt, "PROPERTY_PROMPT must describe the Property specialist's one job"

    lowered = prompt.lower()
    assert "todo" not in lowered, "replace the Module 3.3 prompt scaffold"
    assert "rank" in lowered
    assert any(word in lowered for word in ("home", "property", "listing"))
    assert "constraint" in lowered
    assert "neighborhood" in lowered or "neighbourhood" in lowered
    assert "lend" in lowered or "afford" in lowered
    assert any(phrase in lowered for phrase in ("do not", "don't", "not choose", "never")), (
        "disclaim neighborhood selection and lending so this prompt stays narrower than the "
        "orchestrator and Discover specialist"
    )


def test_property_tools_are_three_factories():
    """Each invocation must receive three fresh tools bound to its own collector."""
    assert len(property_module.PROPERTY_TOOLS) == 3, "Property needs exactly three tool factories"

    for factory in property_module.PROPERTY_TOOLS:
        assert callable(factory)
        assert (
            len(inspect.signature(factory).parameters) == 1
        ), f"{getattr(factory, '__name__', factory)!r} must accept only the collector dict"
        produced = factory({})
        assert callable(produced)
        assert getattr(produced, "is_tool", False) or hasattr(
            produced, "tool_spec"
        ), f"{produced.__name__} must be decorated with agents._runtime.tool"


def test_property_tools_named():
    """The prompt and orchestrator rely on this exact narrow tool vocabulary."""
    assert set(_produced_tools()) == {
        "search_properties",
        "get_walk_times",
        "score_properties",
    }


def test_property_agent_return_contract():
    """The wrapper returns narrative plus the listings captured by its tools."""
    listings = deepcopy(UK_LISTINGS[:2])
    with patch.object(
        property_module,
        "run",
        return_value=("Two homes fit Sarah's constraints.", {"listings": listings}),
    ):
        result = property_module.property_agent(
            "Which home fits best?",
            "sarah",
            {"schools": 90, "commute": 85},
            float(SARAH_BUDGET),
            ["Keynsham"],
        )

    assert set(result) == {"agent", "summary", "listings"}
    assert result["agent"] == "property"
    assert result["summary"] == "Two homes fit Sarah's constraints."
    assert result["listings"] == listings


def test_property_agent_missing_collector_key():
    """Not calling a tool is represented by an empty list, never a KeyError."""
    with patch.object(property_module, "run", return_value=("No search was needed.", {})):
        result = property_module.property_agent(
            "What should I compare?",
            "sarah",
            {},
            float(SARAH_BUDGET),
            ["Keynsham"],
        )

    assert result["listings"] == []


def test_property_agent_consumes_upstream_context():
    """Finance's ceiling and Discover's shortlist must reach the reasoning loop."""
    captured = {}
    priorities = {"schools": 90, "commute": 85}
    neighborhoods = ["Keynsham", "Saltford"]

    def fake_run(prompt, tools, question):
        captured["question"] = question
        return "Ranked.", {"listings": []}

    with patch.object(property_module, "run", side_effect=fake_run):
        property_module.property_agent(
            "Show me specific homes.",
            "sarah",
            priorities,
            float(SARAH_BUDGET),
            neighborhoods,
        )

    question = captured["question"]
    assert "sarah" in question.lower()
    assert str(SARAH_BUDGET) in question.replace(",", "")
    assert all(area in question for area in neighborhoods)
    assert all(str(value) in question for value in priorities.values())


def test_score_properties_uses_the_engine():
    """The score tool adapts to the existing mutating engine instead of reimplementing it."""
    candidates = deepcopy(UK_LISTINGS[:12])
    collected = {"listings": deepcopy(candidates)}
    score_tool = _produced_tools(collected).get("score_properties")
    assert score_tool is not None, "PROPERTY_TOOLS must expose score_properties"

    payload = score_tool(json.dumps(SARAH_CONSTRAINTS))

    expected_state = {
        "properties": deepcopy(candidates),
        "constraints": deepcopy(SARAH_CONSTRAINTS),
    }
    engine_score_properties(expected_state)

    assert collected["listings"] == expected_state["properties"]
    assert json.loads(payload) == expected_state["properties"][:5]
    assert all("constraint_results" in listing for listing in collected["listings"])


def test_score_properties_fills_in_walk_times_the_listing_feed_leaves_out():
    """search_property_listings names each home's nearest school and station but gives no walking
    minutes (Module 2's lesson). Scored as found, every walk must-have read "99 min, unmet" - the
    2026-10-05 dry run printed exactly that for 30 Elm Court, a 12-minute walk. The score tool
    measures any candidate that lacks a walk time before scoring it.
    """
    listing = deepcopy(next(item for item in UK_LISTINGS if item["listing_id"] == "UK-003"))
    listing["nearest_school"] = {"name": listing["nearest_school"]["name"]}
    listing["nearest_station"] = {"name": listing["nearest_station"]["name"]}
    collected = {"listings": [listing]}
    measured = {
        "property_id": "UK-003",
        "walk_times": [
            {"destination": "school", "name": "Wellsway School", "walk_mins": 12, "walkable": True},
            {"destination": "station", "name": "Keynsham", "walk_mins": 8, "walkable": True},
        ],
    }
    school = {"subtype": "school_proximity", "priority": "must", "value": {"school": "Wellsway School", "max_walk_mins": 15}}
    station = {"subtype": "station_proximity", "priority": "must", "value": {"max_walk_mins": 10}}

    with patch.object(property_module, "invoke_tool", return_value=measured) as invoke:
        payload = property_module._score_properties(collected)(json.dumps([school, station]))

    invoke.assert_called_once_with("get_walk_times", {"property_id": "UK-003"})
    results = json.loads(payload)[0]["constraint_results"]
    assert [result["status"] for result in results] == ["met", "met"]


def test_property_description_distinguishes_discover():
    """Tool descriptions give the orchestrator a clear basis for choosing one specialist."""
    description = (property_module.property_agent.__doc__ or "").strip()
    assert description, "property_agent needs a routing description"

    lowered = description.lower()
    assert "todo" not in lowered
    assert any(phrase in lowered for phrase in ("individual home", "individual propert", "listing"))

    discover_description = (discover_agent.__doc__ or "").strip()
    assert discover_description
    assert description.splitlines()[0].lower() != discover_description.splitlines()[0].lower()
