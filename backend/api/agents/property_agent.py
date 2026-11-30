"""Property agent - which home, and why this one.

This is the agent that answers "is UK-001 fairly priced?" and "find houses within walking
distance of the school" - one specific house at a time, never a whole area.

Built from the same four pieces as agents/dream_agent.py, the reference template.

It decides rather than executes: what to search for, whether walking times matter for the
question it was asked, and how to rank what comes back. Scoring is a tool it calls - it is not
the body of the function.

It is the last agent in the chain, so it is handed what the others already worked out:

  priorities      from the Dream agent       what she values, and how much
  budget_ceiling  from the Finance agent     £321,700 for Sarah
  neighborhoods   from the Discover agent    three area names at most
"""

import json

from agents._runtime import as_json, run, tool
from intelligence.scoring_engine import score_properties as engine_score_properties
from partners import invoke_tool

# 1. The prompt: one job, and the jobs it refuses -----------------------------
PROPERTY_PROMPT = """You rank candidate homes against the customer's constraints.

Search the shortlisted neighborhoods within the customer's budget. Check walking times when
school or station proximity matters, then score the candidates and explain each constraint's
status for the strongest matches.

Use the constraint results returned by score_properties as the source of truth. Never claim a
named school or station requirement is met merely because a different destination is nearby.

You do not choose neighborhoods and you do not discuss lending or affordability - other
specialists own those decisions.
"""


# 2. The tools: three factories, no more, shaped like _fetch_transactions in dream_agent.py
#   search_properties  - candidate homes in the shortlisted areas, under the ceiling
#   get_walk_times     - the partner tool you built in Module 2
#   score_properties   - assembles {"properties": ..., "constraints": ...}, hands it to the
#                        existing scoring engine, then reads state["properties"] back out
def _coerce_list(value) -> list:
    """Turn a list-shaped argument into a real list, whatever shape the model actually sent.

    All three tools below declare list parameters, so the model is asked for an array and
    usually sends one. Not always: the same argument turns up as '["Keynsham"]', or as a bare
    'Keynsham', often enough to matter. Rejecting those would put a parameter-validation
    apology exactly where this module's payoff belongs, so every plausible shape is accepted
    and flattened here, once, for all three tools. Returns [] only when there really is nothing
    to work with.
    """
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except ValueError:
            return [text]
        value = parsed if isinstance(parsed, list) else [parsed]
    if not isinstance(value, list):
        value = [] if value is None else [value]
    return [item for item in value if item is not None and item != ""]


def _search_properties(collected: dict):
    @tool
    def search_properties(max_price: float, areas: list, min_bedrooms: int = 1) -> str:
        """Search shortlisted areas for candidate homes within the customer's ceiling."""
        areas = _coerce_list(areas)
        if not areas:
            return as_json({"error": "areas must contain at least one neighborhood name"})

        listings = []
        seen = set()
        for area in areas:
            result = invoke_tool(
                "search_property_listings",
                {
                    "area": str(area),
                    "max_price": max_price,
                    "min_bedrooms": min_bedrooms,
                },
            )
            for listing in result.get("listings", []):
                listing_id = listing.get("id") or listing.get("listing_id") or listing.get("address")
                if listing_id in seen:
                    continue
                seen.add(listing_id)
                listings.append(listing)

        listings.sort(key=lambda listing: listing.get("match_score", 0), reverse=True)
        collected["listings"] = listings
        return as_json({"total": len(listings), "listings": listings[:10]})

    return search_properties


def _get_walk_times(collected: dict):
    @tool
    def get_walk_times(
        property_id: str,
        destinations: list = ["school", "station"],
        threshold_mins: int = 15,
    ) -> str:
        """Check walking times from a candidate home to its nearest school and station.

        destinations takes only the kinds "school" and "station", never a place name such as
        "Wellsway School": the result names the nearest school and station it measured.
        """
        destinations = _coerce_list(destinations)
        if not destinations:
            return as_json({"error": "destinations must contain at least one of school or station"})

        result = invoke_tool(
            "get_walk_times",
            {
                "property_id": property_id,
                "destinations": destinations,
                "threshold_mins": threshold_mins,
            },
        )
        if "error" not in result:
            collected.setdefault("walk_times", {})[property_id] = result
        return as_json(result)

    return get_walk_times


# Enough to rank a shortlist; each lookup is one Gateway call.
MAX_WALK_LOOKUPS = 10
_WALK_DESTINATIONS = {"school": "nearest_school", "station": "nearest_station"}


def _has_walk_times(listing: dict) -> bool:
    return all(isinstance(listing.get(key), dict) and "walk_mins" in listing[key] for key in _WALK_DESTINATIONS.values())


def _merge_walk_times(listing: dict, measured: dict | None) -> None:
    """Copy measured walking minutes onto the listing fields the scoring engine reads."""
    for entry in (measured or {}).get("walk_times", []):
        key = _WALK_DESTINATIONS.get(entry.get("destination"))
        if key and "walk_mins" in entry:
            nearest = listing.get(key) if isinstance(listing.get(key), dict) else {}
            listing[key] = {**nearest, "name": entry.get("name", nearest.get("name", "")), "walk_mins": entry["walk_mins"]}


def _score_properties(collected: dict):
    @tool
    def score_properties(constraints: list) -> str:
        """Rank the fetched candidates against the customer's constraints, per constraint.

        Each constraint is an object, for example {"subtype": "school_proximity",
        "priority": "must", "value": {"school": "Wellsway School", "max_walk_mins": 15}}.
        Pass the customer's stated must-haves, not their priority weightings.
        """
        listings = collected.get("listings") or []
        if not listings:
            return as_json({"error": "no listings - call search_properties first"})
        # The engine reads constraint["subtype"] and constraint["value"], so a bare name has
        # to become an object before it arrives. Otherwise the engine raises on the model's
        # first and most natural guess, and the participant reads an apology instead.
        constraints = [
            item if isinstance(item, dict) else {"subtype": str(item), "priority": "important", "value": {}}
            for item in _coerce_list(constraints)
        ]
        if not constraints:
            return as_json({"error": "constraints must contain at least one constraint"})

        # The listing feed names each home's nearest school and station but not how far away they
        # are, and the engine scores a missing walk as 99 minutes, so every walk must-have would
        # read "unmet". Measure what the feed left out, for the candidates about to be ranked.
        walk_times = collected.setdefault("walk_times", {})
        for listing in listings[:MAX_WALK_LOOKUPS]:
            property_id = listing.get("listing_id") or listing.get("id")
            if not property_id or _has_walk_times(listing):
                continue
            if property_id not in walk_times:
                result = invoke_tool("get_walk_times", {"property_id": property_id})
                if "error" not in result:
                    walk_times[property_id] = result
            _merge_walk_times(listing, walk_times.get(property_id))

        state = {"properties": listings, "constraints": constraints}
        engine_score_properties(state)
        collected["listings"] = state["properties"]
        return as_json(state["properties"][:5])

    return score_properties


PROPERTY_TOOLS = [_search_properties, _get_walk_times, _score_properties]


# 3. The wrapper: how the orchestrator sees this agent ------------------------
@tool
def property_agent(
    question: str,
    customer_id: str,
    priorities: dict,
    budget_ceiling: float,
    neighborhoods: list,
) -> dict:
    """Rank individual homes and explain why each listing fits the customer's constraints.

    Use after Discover has chosen neighborhoods and Finance has supplied a ceiling. Not for
    deciding which areas to explore or what the bank might lend.
    """
    narrative, collected = run(
        PROPERTY_PROMPT,
        PROPERTY_TOOLS,
        f"[customer:{customer_id}] priorities={priorities} ceiling={budget_ceiling} "
        f"areas={neighborhoods} {question}",
    )

    # 4. The return contract: facts, not prose --------------------------------
    return {
        "agent": "property",
        "summary": narrative,
        "listings": collected.get("listings", []),
    }
