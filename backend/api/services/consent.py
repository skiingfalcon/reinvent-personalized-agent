"""POST /consent - the only place an Open Banking grant is written.

WHY THIS EXISTS:
  Consent used to be whatever the model judged the customer's last sentence to mean. "yes, but
  let me know the weather" connected the accounts, and one measured run in six connected without
  asking at all. A bank records consent as an explicit act, so this handler is called by the chat's
  Allow / Not now buttons and by Journey's consent modal, and by nothing else.
  mcp_server/index.py's connect_open_banking reads the grant this writes and refuses without it.

WHY IT CHECKS _authenticated:
  The API Lambda also serves trusted internal calls that carry a session cookie and no login (the
  MCP server runs events that way). None of those may grant consent - only a customer's own
  Cognito-authenticated request. index.py sets the flag on every request, so a client cannot send it.
"""

import json
from datetime import datetime, timezone

from config import get_state, save_state, logger
from services.simulate import handle_simulate

SCOPES = {"open_banking": "connect_open_banking"}


def handle_consent(body: dict, session_id: str) -> dict:
    """Record Allow or Not now for one scope; Allow also runs the connection it permits."""
    if not body.get("_authenticated"):
        return {"error": "Consent must come from the customer's own signed-in session."}
    scope = body.get("scope")
    decision = body.get("decision")
    if scope not in SCOPES or decision not in ("allow", "decline"):
        return {"error": "Expected scope 'open_banking' and decision 'allow' or 'decline'."}

    now = datetime.now(timezone.utc).isoformat()
    state = get_state(session_id)
    record = {"granted_at": now} if decision == "allow" else {"declined_at": now}
    state.setdefault("consent", {})[scope] = record
    state.pop("pending_consent", None)
    # The click happens outside the conversation, so the agent's history still says "consent
    # required". chat.py opens the next turn with this, once (see _take_consent_news).
    state["consent_news"] = decision
    save_state(state, session_id)
    logger.info(json.dumps({"action": "consent", "scope": scope, "decision": decision, "session_id": session_id}))

    if decision == "decline":
        return {"status": "declined", "scope": scope}
    result = handle_simulate({**body, "event": SCOPES[scope]}, session_id)
    return {**result, "status": "connected", "scope": scope}
