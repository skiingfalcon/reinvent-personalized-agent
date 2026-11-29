"""Discover agent - which areas the customer should look in, and which they should not.

Built from the same four pieces as dream_agent.py.

It answers "what would the school situation be in Keynsham?" with at most three areas and a
reason each - "Keynsham first: Wellsway School a 12-minute walk, the station 8 minutes."
Twenty UK suburbs go in; three names come out.

Where it stops is the point. It does not rank the actual houses inside those areas, and it says
nothing about lending. Ranking homes is the Property agent's job, and the handoff between the
two - Discover narrows to areas, Property searches within them - is the sequencing you wire up
in Module 3.

One thing to know about the data: the areas arrive already scored by the pipeline behind
pull_suburb_data, against the priorities the Dream agent inferred from spending. So this agent
never needs to ask the customer what matters to them - and its prompt says so twice, because a
model handed an optional priorities argument will otherwise ask for it and stall.
"""

from agents._runtime import as_json, run, tool
from partners import invoke_tool

DISCOVER_PROMPT = """You rank neighborhoods against a customer's weighted priorities.

Pull the area data, score it against their priorities, and explain why the top areas fit.

The areas come back already scored against the customer's own priorities, which the bank infers
from their spending. NEVER ask the customer to supply, confirm or weight their priorities, and
never make a shortlist conditional on them answering - call fetch_areas, then score_areas.

Return a shortlist of no more than three. You do not rank individual homes and you do not
discuss lending.
"""

SHORTLIST_SIZE = 3   # never hand the customer more than three areas to weigh up


def _fetch_areas(collected: dict):
    @tool
    def fetch_areas(customer_id: str) -> str:
        """Retrieve candidate neighborhoods and their characteristics for this market."""
        # pull_suburb_data is keyed on the current backend session, not the profile id passed to
        # this specialist. partners.invoke_tool() adds that server-owned session identity.
        result = invoke_tool("pull_suburb_data")
        collected["areas"] = result.get("top_5") or result.get("suburbs") or []
        return as_json(collected["areas"])
    return fetch_areas


def _score_areas(collected: dict):
    @tool
    def score_areas(priorities_json: str = "") -> str:
        """Rank the fetched neighborhoods, with match reasons.

        Priorities are optional. The areas arrive already scored against the priorities the bank
        inferred from the customer's spending, so this never needs asking the customer for them.
        """
        import json as _json
        areas = collected.get("areas") or []
        if not areas:
            return as_json({"error": "no areas - call fetch_areas first"})
        try:
            priorities = _json.loads(priorities_json) if priorities_json else {}
        except (ValueError, TypeError):
            priorities = {}
        if not isinstance(priorities, dict):
            priorities = {}
        ranked = []
        for area in areas:
            scores = area.get("scores") or {}
            if scores and priorities:
                total = sum(priorities.values()) or 1
                weighted = sum(scores.get(k, 0) * w for k, w in priorities.items()) / total
                reasons = [f"{k} {scores[k]}/100"
                           for k in sorted(priorities, key=lambda x: -priorities[x])
                           if k in scores][:3]
            else:
                # pull_suburb_data drops the per-dimension scores, so there is nothing here
                # to re-weight. Keep the overall match the pipeline already worked out.
                weighted = float(area.get("match") or 0)
                reasons = [f"overall match {weighted:g}/100"]
            ranked.append({"name": area.get("name"), "match": round(weighted, 1),
                           "reasons": reasons})
        ranked.sort(key=lambda a: -a["match"])
        collected["ranked"] = ranked
        collected["shortlist"] = [a["name"] for a in ranked[:SHORTLIST_SIZE]]
        return as_json(ranked[:SHORTLIST_SIZE])
    return score_areas


DISCOVER_TOOLS = [_fetch_areas, _score_areas]


@tool
def discover_agent(question: str, customer_id: str, priorities: dict | None = None) -> dict:
    """Rank neighborhoods against the customer's priorities and return a shortlist.

    Use for questions about where to look or which areas suit the customer. Not for
    individual properties.
    """
    narrative, collected = run(DISCOVER_PROMPT, DISCOVER_TOOLS,
                               f"[customer:{customer_id}] priorities={priorities} {question}")
    return {
        "agent": "discover",
        "summary": narrative,
        "ranked": collected.get("ranked", []),
        "shortlist": collected.get("shortlist", []),
    }
