"""
Housing Ecosystem API Lambda — single Lambda handling all HTTP + WebSocket routes.

ROUTES:
  GET  /state      → handle_get_state     — returns full session state
  POST /simulate   → handle_simulate      — triggers events (OB, life profile, life events)
  POST /consent    → handle_consent       — Allow / Not now for Open Banking (the only grant writer)
  POST /chat       → handle_chat          — conversational agent (AgentCore or fallback)
  POST /search     → handle_search        — natural language property search
  POST /profile    → handle_switch_profile — persona switching
  POST /dismiss    → handle_dismiss       — remove an alert
  POST /warmup     → warmup_agentcore     — pre-warm agent Runtime
  GET  /profiles   → handle_list_profiles — list available personas
  GET  /health     → handle_health        — health check
  GET  /metrics    → handle_metrics       — demo metrics

WEBSOCKET:
  $connect    → log connection
  $disconnect → log disconnection
  sendMessage → handle_chat_ws (streaming chat via WebSocket)

WHY SINGLE LAMBDA:
  One Lambda stays warm across all routes. Cold starts affect one endpoint = all endpoints.
  Preferable to per-route Lambdas where each has independent cold start.

CORS:
  Handled via _cors_headers() — allows CloudFront origin + localhost for dev.
"""

# --- vendored dependencies -------------------------------------------------
# scripts/deploy.sh installs third-party packages (Strands) into ./vendor at deploy time.
# This must run BEFORE any import that reaches agents/, or the orchestrator falls back to
# the stub Agent and silently degrades.
import os as _os
import sys as _sys

_vendor = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "vendor")
if _os.path.isdir(_vendor) and _vendor not in _sys.path:
    _sys.path.insert(0, _vendor)
# ---------------------------------------------------------------------------
import json
import traceback

from config import (
    logger, _cors_headers,
    build_session_id, get_active_profile, set_active_profile, DEFAULT_PROFILE_ID,
)
from middleware import timed
from services import (
    handle_get_state, handle_list_profiles, handle_switch_profile,
    handle_simulate, handle_search, handle_dismiss, handle_health, handle_metrics,
    handle_settings, handle_consent,
)
from chat import handle_chat, handle_chat_ws, warmup_agentcore


def handler(event, context):
    request_id = context.aws_request_id if context else "local"

    # WebSocket events have requestContext.eventType
    event_type = event.get("requestContext", {}).get("eventType")
    if event_type:
        return _handle_websocket(event, event_type, request_id)

    # HTTP API handling
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    origin = event.get("headers", {}).get("origin", "")
    headers = _cors_headers(origin)

    # API versioning: strip /v1 prefix so handlers don't need to know about it
    path = path.removeprefix("/v1")

    if method == "OPTIONS":
        return {"statusCode": 200, "headers": headers, "body": ""}

    try:
        body = json.loads(event.get("body", "{}")) if event.get("body") else {}
    except (json.JSONDecodeError, TypeError):
        return {"statusCode": 400, "headers": headers, "body": json.dumps({"error": "Invalid JSON body", "request_id": request_id})}

    # For GET requests, merge query string params into body
    if method == "GET":
        query_params = event.get("queryStringParameters") or {}
        body.update(query_params)

    # Inject JWT claims so handlers can identify the user
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    if claims:
        body["_claims"] = claims

    # --- Session identity ---
    # Browser calls are JWT-authed → server-authoritative via the active-persona pointer.
    # Internal service calls (MCP server → api Lambda) carry NO JWT and relay the target
    # session via the he_session cookie (see mcp_server _invoke_event). Honor that trusted
    # internal channel so agent-driven events write to the correct session.
    sub = claims.get("sub") if claims else None
    cookie_session = None
    cookie_str = event.get("headers", {}).get("cookie", "") or ""
    for part in cookie_str.split(";"):
        if "he_session=" in part:
            cookie_session = part.split("he_session=")[1].strip()
            break

    if sub:
        if path == "/profile" and method == "POST":
            # Explicit persona switch — this action sets the active persona.
            profile_id = body.get("profile_id", DEFAULT_PROFILE_ID)
            set_active_profile(sub, profile_id)
        else:
            # Every other route reads the active persona pointer.
            profile_id = get_active_profile(sub)
            if not profile_id:
                # First login (or pointer expired) → default persona, and remember it.
                profile_id = DEFAULT_PROFILE_ID
                set_active_profile(sub, profile_id)
        session_id = build_session_id(sub, profile_id)
        body["_profile_id"] = profile_id  # handlers use this instead of parsing session_id
    elif cookie_session:
        # Trusted internal call (e.g. MCP server) relaying an explicit session id.
        session_id = cookie_session
        body["_profile_id"] = None
    else:
        # Unauthenticated route (e.g. /health) — anonymous demo bucket.
        session_id = "demo-sarah"
        body["_profile_id"] = DEFAULT_PROFILE_ID

    # Set here, on every request, so a client cannot send it: services/consent.py grants Open Banking
    # consent only to a Cognito-authenticated caller, never to an internal cookie-session call.
    body["_authenticated"] = bool(sub)

    logger.info(json.dumps({"action": "request", "method": method, "path": path, "request_id": request_id}))

    routes = {
        ("GET", "/state"): handle_get_state,
        ("POST", "/state"): handle_get_state,
        ("GET", "/profiles"): handle_list_profiles,
        ("POST", "/profile"): handle_switch_profile,
        ("POST", "/simulate"): handle_simulate,
        ("POST", "/consent"): handle_consent,
        ("POST", "/search"): handle_search,
        ("POST", "/dismiss"): handle_dismiss,
        ("POST", "/chat"): handle_chat,
        ("POST", "/warmup"): lambda body, sid: warmup_agentcore(sid),
        ("GET", "/health"): handle_health,
        ("GET", "/metrics"): handle_metrics,
        ("GET", "/settings"): handle_settings,
        ("POST", "/settings"): handle_settings,
    }

    handler_fn = routes.get((method, path))
    if not handler_fn:
        return {"statusCode": 404, "headers": headers, "body": json.dumps({"error": "Not found", "request_id": request_id})}

    try:
        result = timed(handler_fn, body, session_id, method, path, request_id)
        # Session identity is now server-authoritative (Cognito sub + active-persona pointer);
        # the he_session cookie is no longer used for identity. session_id is returned in the body.
        return {"statusCode": 200, "headers": headers, "body": json.dumps({**result, "request_id": request_id}, default=str)}
    except Exception as e:
        logger.error(json.dumps({"action": "unhandled_error", "method": method, "path": path, "error": str(e), "traceback": traceback.format_exc(), "request_id": request_id}))
        return {"statusCode": 500, "headers": headers, "body": json.dumps({"error": "Internal server error", "request_id": request_id})}


def _handle_websocket(event, event_type, request_id):
    """Handle WebSocket $connect, $disconnect, and sendMessage events."""
    connection_id = event["requestContext"]["connectionId"]

    if event_type == "CONNECT":
        logger.info(json.dumps({"action": "ws_connect", "connection_id": connection_id}))
        return {"statusCode": 200}

    if event_type == "DISCONNECT":
        logger.info(json.dumps({"action": "ws_disconnect", "connection_id": connection_id}))
        return {"statusCode": 200}

    if event_type == "MESSAGE":
        try:
            body = json.loads(event.get("body", "{}"))
        except (json.JSONDecodeError, TypeError):
            return {"statusCode": 400}

        # The frontend relays the backend-ISSUED session_id (from /state, /profile, /settings).
        # It never invents one. If it's missing, handle_chat_ws fails loud rather than
        # ghost-writing to a fabricated session (which used to lose the transcript).
        ws_session_id = body.get("session_id")

        # Extract WebSocket API endpoint for posting messages back
        domain = event["requestContext"]["domainName"]
        stage = event["requestContext"]["stage"]
        endpoint_url = f"https://{domain}/{stage}"

        handle_chat_ws(body, ws_session_id, connection_id, endpoint_url)
        return {"statusCode": 200}

    return {"statusCode": 200}
