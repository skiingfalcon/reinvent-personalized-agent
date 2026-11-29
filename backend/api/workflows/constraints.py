"""Constraint events — thin wrappers that delegate scoring to intelligence/.

EXPORTED (event handlers):
  event_update_priorities(state)   — legacy priority update, triggers rescore
  event_stub_constraints(state)    — inject demo constraints for testing

DELEGATES TO:
  intelligence.scoring_engine      — actual scoring logic
"""
from intelligence.scoring_engine import score_suburbs, score_properties
from intelligence.scoring_engine import compute_weight as _compute_constraint_weight
from intelligence.scoring_engine import evaluate_suburb as _evaluate_constraint_suburb
from intelligence.scoring_engine import evaluate_property as _evaluate_constraint_property
from intelligence.scoring_engine import normalise_value as _normalise_value
from intelligence.scoring_engine import normalise_subtype as _normalise_subtype

# Re-export for backwards compatibility (events/__init__.py imports these)
score_suburbs_with_constraints = score_suburbs
score_properties_with_constraints = score_properties


def _rescore(state: dict) -> None:
    """Re-score suburbs and properties against the current constraints and priorities.

    score_properties() re-scores state["properties"], the joined view services/state.py rebuilds
    from scored_properties on every read, so on its own a change never reached the Discover page.
    When properties have been scored before, re-run the pipeline that writes scored_properties.
    """
    score_suburbs(state)
    if state.get("scored_properties"):
        from workflows.lifecycle import event_pull_properties
        event_pull_properties(state)
    else:
        score_properties(state)


def event_update_priorities(state: dict, priorities: dict = None) -> dict:
    """Update life_profile priorities directly. Triggers rescore."""
    if priorities is None:
        return state
    if "life_profile" not in state or state["life_profile"] is None:
        state["life_profile"] = {"priorities": priorities}
    else:
        state["life_profile"]["priorities"] = priorities
    _rescore(state)
    return state


def event_stub_constraints(state: dict) -> dict:
    """Inject Sarah's constraints in Track 1's exact schema for demo testing."""
    state["constraints"] = [
        {"id": "school-kid", "type": "spatial", "subtype": "school_proximity", "for": "Jenny",
         "label": "Walking distance to high school", "value": {"school": "Wellsway School", "max_walk_mins": 15},
         "priority": "must", "quote": "walking distance to their new school", "source": "conversation"},
        {"id": "station-jenny", "type": "spatial", "subtype": "station_proximity", "for": "Jenny",
         "label": "Walking distance to station", "value": {"max_walk_mins": 10},
         "priority": "must", "quote": "Jenny is close to the station — ideally walking", "source": "conversation"},
        {"id": "parking-household", "type": "lifestyle", "subtype": "parking", "for": "household",
         "label": "Single car household", "value": {"parking_required": False},
         "priority": "important", "quote": "maintain one car", "source": "conversation"},
    ]
    if state.get("life_profile") and state["life_profile"].get("priorities"):
        state["life_profile"]["priorities"]["schools"] = 95
        state["life_profile"]["priorities"]["commute"] = 90
    # The demo replaces the constraint set, so its visible profile must replace old stated needs too.
    life_profile = state.get("life_profile")
    if life_profile:
        inferred = [a for a in life_profile.get("attributes", []) if a.get("source") != "conversation"]
        stated = [
            {"label": c["label"], "for": c["for"], "source": "conversation",
             "quote": c["quote"], "icon": "\U0001f4ac"}
            for c in state["constraints"]
        ]
        life_profile["attributes"] = inferred + stated
        from intelligence.intent_engine import generate_dream_brief
        generate_dream_brief(state)
        for constraint in state["constraints"]:
            bucket = {"must": "must_have", "important": "important"}.get(
                constraint["priority"], "nice_to_have"
            )
            member = constraint.get("for")
            item = constraint["label"] + (f" ({member})" if member and member != "household" else "")
            state["dream_brief"][bucket].insert(0, item)
    _rescore(state)
    return state
