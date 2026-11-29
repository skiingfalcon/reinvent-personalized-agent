"""Event dispatch registry. Import all event modules and expose EVENT_HANDLERS + process_event."""
import json
from config import get_state, save_state, logger

from intelligence.scoring_engine import score_suburbs, score_properties

from workflows.ecosystem import (
    event_connect_open_banking, event_run_credit_check,
    event_get_valuations, event_check_land_registry, event_fetch_insurance,
)
from workflows.lifecycle import (
    event_pull_properties, event_salary_increase, event_time_advance_6m,
    event_property_browsing, event_solicitor_complete,
    event_rate_change, event_insurance_gap, event_lease_renewal,
    event_reset, event_reset_cache, event_reset_profile,
)
from workflows.life_profile import (
    event_generate_life_profile, event_pull_suburb_data,
    event_generate_dream_brief, event_life_change_expecting, event_life_change_new_job,
)
from workflows.constraints import (
    event_update_priorities, event_stub_constraints,
)

# Backwards-compat aliases
score_suburbs_with_constraints = score_suburbs
score_properties_with_constraints = score_properties


def event_rescore_constraints(state: dict) -> dict:
    """Re-score suburbs and properties using the scoring engine."""
    if state.get("suburbs"):
        score_suburbs(state)
    if state.get("properties"):
        score_properties(state)
    return state

EVENT_HANDLERS = {
    "connect_open_banking": event_connect_open_banking,
    "pull_properties": event_pull_properties,
    "run_credit_check": event_run_credit_check,
    "get_valuations": event_get_valuations,
    "check_land_registry": event_check_land_registry,
    "fetch_insurance": event_fetch_insurance,
    "salary_increase": event_salary_increase,
    "time_advance_6m": event_time_advance_6m,
    "property_browsing": event_property_browsing,
    "solicitor_complete": event_solicitor_complete,
    "rate_change": event_rate_change,
    "insurance_gap": event_insurance_gap,
    "lease_renewal": event_lease_renewal,
    "generate_life_profile": event_generate_life_profile,
    "pull_suburb_data": event_pull_suburb_data,
    "generate_dream_brief": event_generate_dream_brief,
    "life_change_expecting": event_life_change_expecting,
    "life_change_new_job": event_life_change_new_job,
    "reset": event_reset,
    "reset_cache": event_reset_cache,
    "reset_profile": event_reset_profile,
    "update_priorities": event_update_priorities,
    "stub_constraints": event_stub_constraints,
    "rescore_constraints": event_rescore_constraints,
    "update_constraints": lambda state: _event_update_constraints(state),
}


def _event_update_constraints(state: dict) -> dict:
    """Update constraints directly (from UI removal). Rescores after."""
    score_suburbs(state)
    score_properties(state)
    return state


def process_event(event_type, session_id="demo"):
    """Dispatch event to the appropriate handler and save state."""
    state = get_state(session_id)
    state["_session_id"] = session_id
    handler_fn = EVENT_HANDLERS.get(event_type)
    if handler_fn:
        state = handler_fn(state)
    state.pop("_session_id", None)
    save_state(state, session_id)

    # Validate expected fields were populated
    expected = {
        "connect_open_banking": ["affordability", "readiness"],
        "generate_life_profile": ["life_profile"],
        "pull_suburb_data": ["scored_suburbs"],
        "pull_properties": ["scored_properties"],
    }
    if event_type in expected:
        missing = [f for f in expected[event_type] if not state.get(f)]
        if missing:
            logger.warning(json.dumps({"action": "event_state_incomplete", "event": event_type, "session_id": session_id, "missing_fields": missing}))

    return state
