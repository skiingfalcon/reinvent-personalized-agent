"""Settings service — dismiss, settings, health, metrics."""
import json

from config import (
    PROFILES, REGIONS, BEDROCK_MODELS, DEFAULT_STATE,
    get_state, save_state, logger, table,
    build_session_id, set_active_profile, get_model, set_model,
)


def handle_dismiss(body: dict, session_id: str) -> dict:
    """Remove an alert by ID from state."""
    alert_id = body.get("alert_id")
    state = get_state(session_id)
    state["alerts"] = [alert for alert in state.get("alerts", []) if alert.get("id") != alert_id]
    save_state(state, session_id)
    return {"status": "dismissed", "alert_id": alert_id}


def handle_settings(body: dict, session_id: str) -> dict:
    """Get or update demo settings (region, model).

    Region change = move to the region's default persona session (its own {sub}-{persona}
    row), wipe that persona's chat (region switch wipes chat by design), and repoint the
    active-persona pointer. The previous persona's row is left untouched (no pollution).
    """
    region = body.get("region")
    model = body.get("model")
    claims = body.get("_claims") or {}
    sub = claims.get("sub")

    # Model is a GLOBAL, deployment-wide setting. Only accept ids the deployment offers
    # (BEDROCK_MODELS) — the Settings modal is populated from exactly that list.
    if model and model in BEDROCK_MODELS:
        set_model(model)

    if region and region in REGIONS:
        # Resolve the region's default persona.
        region_profiles = [p for p in PROFILES.values() if p.get("region") == region]
        persona = region_profiles[0] if region_profiles else None
        persona_id = persona.get("id") if persona else None

        # Destination session is the region persona's own row (server-derived).
        dest_session = build_session_id(sub, persona_id) if (sub and persona_id) else session_id
        dest = get_state(dest_session)
        if not (dest.get("profile") and dest.get("profile", {}).get("id") == persona_id):
            dest = {**DEFAULT_STATE, "profile": persona, "region": region, "alerts": []}
        # Region switch wipes chat (accepted trade-off); long-term memory persists.
        dest["chat_history"] = []
        save_state(dest, dest_session)

        # Repoint the login at the region persona's session.
        if sub and persona_id:
            set_active_profile(sub, persona_id)

        dest["region_config"] = REGIONS[region]
        return {
            "status": "updated",
            "region": region,
            "model": get_model(),
            "profile": persona_id,
            "session_id": dest_session,
            "state": {**dest, "session_id": dest_session},
        }

    if model:
        # Model-only change (already applied globally above).
        state = get_state(session_id)
        return {"status": "updated", "region": state.get("region"), "model": get_model(), "profile": state.get("profile", {}).get("id"), "session_id": session_id}

    state = get_state(session_id)
    current_region = state["region"]
    return {
        "region": current_region,
        "model": get_model(),
        "region_config": REGIONS[current_region],
        "available_regions": list(REGIONS.keys()),
        "available_models": BEDROCK_MODELS,
    }


def handle_health(body: dict, session_id: str) -> dict:
    """Health check that validates DynamoDB connectivity."""
    try:
        table.get_item(Key={"session_id": "__health_check__"})
        return {"status": "ok", "dynamodb": "connected"}
    except Exception as e:
        logger.warning(json.dumps({"action": "health_check_failed", "error": str(e)}))
        return {"status": "degraded", "dynamodb": "error"}


def handle_metrics(body: dict, session_id: str) -> dict:
    """Platform operator view: session stats derived from current state."""
    state = get_state(session_id)
    profile = state.get("profile", {})
    return {
        "profile": profile.get("short_name", "None"),
        "readiness_score": state.get("readiness", {}).get("score") if state.get("readiness") else None,
        "affordability_connected": state.get("affordability") is not None,
        "properties_found": len(state.get("properties") or []),
        "suburbs_scored": len(state.get("suburbs") or []),
        "journey_stage": state.get("journey", {}).get("current_stage", 0),
        "alerts_active": len(state.get("alerts") or []),
        "chat_messages": len(state.get("chat_history") or []),
        "life_profile_generated": state.get("life_profile") is not None,
        "dream_brief_generated": state.get("dream_brief") is not None,
        "ecosystem_connections": sum([
            state.get("readiness") is not None,
            state.get("affordability", {}).get("credit_score") is not None if state.get("affordability") else False,
            any(p.get("valuation") for p in (state.get("properties") or [])),
            state.get("journey", {}).get("stages", [{}])[2].get("sub") is not None if len(state.get("journey", {}).get("stages", [])) > 2 else False,
            any(a.get("type") == "protect" for a in (state.get("alerts") or [])),
        ]),
    }
