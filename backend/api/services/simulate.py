"""Simulate service — POST /simulate (dispatches to workflows)."""
import json

from config import (
    get_state, save_state, logger, table,
    PROFILES, DEFAULT_STATE, DEFAULT_PROFILE_ID, build_session_id, set_active_profile,
)
from workflows import EVENT_HANDLERS, process_event
from intelligence.engage_engine import build_proactive_message


def _stop_agent_session(session_id: str, region: str) -> None:
    """Stop the AgentCore runtime session so the agent forgets the prior conversation.

    The id must match the one chat invokes, so it comes from chat.build_runtime_session_id rather
    than a second copy of the formula - a copy went stale when AGENT_VERSION was added, and stopping
    a session that does not exist fails silently (see the except below).
    """
    try:
        import boto3
        from config import REGION
        from chat import AGENT_RUNTIME_ARN, build_runtime_session_id
        runtime_session_id = build_runtime_session_id(region, session_id)
        boto3.client("bedrock-agentcore", region_name=REGION).stop_runtime_session(
            agentRuntimeArn=AGENT_RUNTIME_ARN, runtimeSessionId=runtime_session_id)
    except Exception as e:
        logger.warning(json.dumps({"action": "stop_agent_session_failed", "session_id": session_id, "error": str(e)}))


def _reset_demo(body: dict, session_id: str) -> dict:
    """Full demo reset: wipe ALL of this login's persona sessions (chat + state),
    clear long-term memory, AND stop each AgentCore runtime session so the agent
    forgets prior conversations. Then repoint to the default persona.

    Identity (the Cognito sub) is resolved HERE, in the service layer, because this is
    where JWT claims are available — the pure event handlers stay identity-free.
    """
    from memory import clear_memories
    claims = body.get("_claims") or {}
    sub = claims.get("sub")
    cleared = 0

    def _wipe(sid: str) -> bool:
        """Clear memory + stop agent + remove the row. Returns True if it held data.

        Deletes the row when permitted; if DeleteItem is denied, falls back to blanking
        (writing DEFAULT_STATE) so no data ever survives a reset regardless of IAM.
        """
        state = get_state(sid)
        had_data = bool(state.get("profile") or state.get("chat_history") or state.get("readiness"))
        region = state.get("region", "uk")
        if had_data:
            state["_session_id"] = sid
            clear_memories(state)          # long-term memory (best-effort; see D-1)
            _stop_agent_session(sid, region)  # agent forgets the conversation
        try:
            table.delete_item(Key={"session_id": sid})  # remove the row entirely — no orphans
        except Exception as e:
            logger.warning(json.dumps({"action": "reset_delete_failed", "session_id": sid, "error": str(e)}))
            if had_data:  # fallback: ensure no data remains even without DeleteItem
                try:
                    save_state({**DEFAULT_STATE, "region": region}, sid)
                except Exception:
                    pass
        return had_data

    if sub:
        # Clear every key variant for this login across ALL personas:
        #   canonical {sub}-{persona}, legacy {sub[:8]}-{persona}, and ghost demo-{persona}.
        sub_short = sub[:8]
        for profile_id in list(PROFILES.keys()):
            for sid in (build_session_id(sub, profile_id), f"{sub_short}-{profile_id}", f"demo-{profile_id}"):
                if _wipe(sid):
                    cleared += 1
        # Remove the active-persona pointer so the next load starts clean at the default.
        try:
            table.delete_item(Key={"session_id": f"user:{sub}"})
        except Exception:
            pass
        set_active_profile(sub, DEFAULT_PROFILE_ID)
    else:
        # Anonymous fallback — clear only the current session.
        if _wipe(session_id):
            cleared = 1

    logger.info(json.dumps({"action": "reset_demo", "sessions_cleared": cleared}))
    return {"status": "processed", "event": "reset", "scope": "demo", "sessions_cleared": cleared}


def handle_simulate(body: dict, session_id: str) -> dict:
    """Trigger a workflow, process it, and return any proactive chat message."""
    event_type = body.get("event")

    if not event_type:
        return {"error": "Missing required field: event"}

    if event_type.startswith("set_intent:"):
        intent_id = event_type.split(":", 1)[1]
        state = get_state(session_id)
        state["intent"] = intent_id
        save_state(state, session_id)
        return {"status": "processed", "event": event_type, "intent": intent_id}

    # "reset" = demo-wide reset (all personas for this login). Handled here because it
    # needs identity. "reset_profile" stays a per-session event via process_event.
    if event_type == "reset":
        return _reset_demo(body, session_id)

    # Set by mcp_server's connect_open_banking when it refuses for want of a click: marks the session
    # as waiting, which is what makes the chat draw Allow / Not now. It grants nothing - only
    # services/consent.py writes a grant. Handled here so get_state() supplies a complete state.
    if event_type == "request_consent":
        state = get_state(session_id)
        state["pending_consent"] = "open_banking"
        save_state(state, session_id)
        return {"status": "processed", "event": event_type}

    # A fresh conversation for this persona and nothing else: the chat transcript goes, and the
    # Runtime session is stopped so the agent forgets it too. Profile, readiness, properties, Life
    # DNA and long-term Memory stay. Reset Demo was the only way to clear the chat before (dry run,
    # Oct 2026), and it takes the whole demo with it. Module 4's "does the preference survive a new
    # conversation" is exactly this button followed by the recall question.
    if event_type == "new_conversation":
        state = get_state(session_id)
        state["chat_history"] = []
        state.pop("pending_consent", None)
        save_state(state, session_id)
        _stop_agent_session(session_id, state.get("region", "uk"))
        return {"status": "processed", "event": event_type}

    if event_type not in EVENT_HANDLERS:
        return {"error": f"Unknown event: {event_type}", "valid_events": list(EVENT_HANDLERS.keys())}

    if event_type == "update_constraints" and "constraints" in body:
        state = get_state(session_id)
        state["constraints"] = body["constraints"]
        save_state(state, session_id)

    logger.info(json.dumps({"action": "simulate", "event": event_type, "session_id": session_id}))
    process_event(event_type, session_id)
    result = {"status": "processed", "event": event_type}

    state = get_state(session_id)
    proactive = build_proactive_message(event_type, state)
    if proactive:
        result["proactive_message"] = proactive
    return result
