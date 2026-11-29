"""
Partners — external data integrations via MCP.

Invokes partner tools on the MCP Lambda. Production swap = re-register URL.

Architecture (two paths, same destination):

  Chat (async, latency-tolerant):
    User → API Lambda → AgentCore Runtime → Strands Agent
      → MCPClient discovers tools via Gateway (MCP protocol)
      → Gateway routes to MCP Mock Lambda
      → Agent reasons and responds

  Simulate (sync, latency-sensitive):
    Button → API Lambda → invoke_tool() → Gateway (MCP protocol) → MCP Mock Lambda
      → Returns data → events/ applies to state

Both paths hit the SAME MCP Mock Lambda, and both now speak MCP. invoke_tool() prefers
the Gateway whenever GATEWAY_URL is set, and falls back to a direct Lambda invoke when it
is not available or when the Gateway cannot serve the call. Every invocation logs
which path served it, so "did the Gateway route this?" is answerable from CloudWatch.

Three things send a call to the fallback, and all three are logged:
  - no target registered for the tool  (gateway_tool_unregistered)
  - the Gateway rejected the call      (gateway_tool_rejected)
  - transport or parse failure         (gateway_invoke_error)

The middle one is easy to trip: the Gateway validates arguments against the registered
inputSchema, a direct Lambda invoke does not. get_property_valuation is the live example —
its target requires property_id, while workflows/ecosystem.py passes price, so that call
reaches the tool only via the fallback.

WHY the Gateway is preferred here: it is the only thing that exercises a Gateway target
registration. A direct Lambda invoke reaches the tool function even when the target was
never registered, which makes a broken registration look like a working one. The hop costs
~1.3s cold and ~0.4s warm — the "~30s cold start" that once justified bypassing MCP is the
AgentCore *Runtime*, a different component, and does not apply to the Gateway.

Production: replace MCP Mock Lambda with real partner MCP servers.
The Gateway targets just point to different URLs.
"""
import json
import os
import urllib.request
from contextlib import contextmanager
from contextvars import ContextVar

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from config import REGION, logger

_client = None
MCP_LAMBDA = os.environ.get("MCP_LAMBDA", "housing-ecosystem-mcp-server")

# Set by infra/02-api.yaml from the GatewayUrl parameter deploy.sh resolves per account.
# Empty means no Gateway was deployed; invoke_tool() then uses the direct path only.
GATEWAY_URL = os.environ.get("GATEWAY_URL", "")
GATEWAY_TIMEOUT_SECS = 10

# The Gateway's inbound auth is AWS IAM, so every call is SigV4-signed with this
# Lambda's own role credentials. The service name is the one AgentCore signs the
# gateway data plane as; InvokeGateway on the gateway ARN is granted in CDK.
_GATEWAY_SIGV4_SERVICE = "bedrock-agentcore"

# Bare tool name → namespaced Gateway name ("get_walk_times" → "walkTimes___get_walk_times").
# Resolved once per warm Runtime worker from tools/list, because the target prefix is chosen by whoever
# registered the target and cannot be hardcoded.
_gateway_tools: dict[str, str] | None = None

# Specialist tools run one level below the Personal Banker, so AgentCore's hook cannot inject
# request identity into their direct invoke_tool() calls. Keep that identity in ContextVars for
# the duration of one banker turn. ContextVars are request-local even when a warm worker handles
# overlapping requests.
_request_session_id: ContextVar[str | None] = ContextVar("partner_session_id", default=None)
_request_profile_id: ContextVar[str | None] = ContextVar("partner_profile_id", default=None)
_SESSION_TOOLS = {
    "update_session",
    "connect_open_banking",
    "build_life_profile",
    "pull_suburb_data",
    "pull_properties",
}
_PROFILE_TOOLS = {
    "get_open_banking_data",
    "get_readiness_score",
    "get_affordability",
    "get_credit_report",
}


@contextmanager
def partner_context(session_id: str | None, profile_id: str | None):
    """Make request identity available to specialist partner calls for one banker turn."""
    session_token = _request_session_id.set(session_id)
    profile_token = _request_profile_id.set(profile_id)
    try:
        yield
    finally:
        _request_session_id.reset(session_token)
        _request_profile_id.reset(profile_token)


def _with_request_identity(tool_name: str, params: dict) -> dict:
    """Add only the identity fields declared by this Gateway tool's schema."""
    enriched = dict(params)
    session_id = _request_session_id.get()
    profile_id = _request_profile_id.get()
    if tool_name in _SESSION_TOOLS and session_id:
        enriched["session_id"] = session_id
    if tool_name in _PROFILE_TOOLS and profile_id:
        enriched["profile_id"] = profile_id
    return enriched


def _parse_rpc(raw: str) -> dict:
    """Read a JSON-RPC response, which may arrive as plain JSON or inside an SSE frame."""
    text = raw.strip()
    if text.startswith("event:") or text.startswith("data:"):
        payloads = [line[len("data:"):].strip() for line in text.splitlines() if line.startswith("data:")]
        text = payloads[-1] if payloads else ""
    return json.loads(text) if text else {}


def _gateway_rpc(method: str, params: dict | None = None) -> dict:
    """POST one JSON-RPC call to the Gateway's MCP endpoint, SigV4-signed."""
    body: dict = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    payload = json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json,text/event-stream"}
    # Sign with this Lambda's role credentials. SigV4 hashes the body, so sign the
    # exact bytes we send; a mismatch is a 403 from the Gateway.
    aws_request = AWSRequest(method="POST", url=GATEWAY_URL, data=payload, headers=headers)
    credentials = boto3.Session().get_credentials()
    SigV4Auth(credentials, _GATEWAY_SIGV4_SERVICE, REGION).add_auth(aws_request)
    request = urllib.request.Request(
        GATEWAY_URL,
        data=payload,
        headers=dict(aws_request.headers),
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=GATEWAY_TIMEOUT_SECS) as response:
        return _parse_rpc(response.read().decode())


def _resolve_gateway_name(tool_name: str) -> str | None:
    """Map a bare tool name to its namespaced Gateway name. None if it is not registered."""
    global _gateway_tools
    if _gateway_tools is None:
        listed = (_gateway_rpc("tools/list").get("result") or {}).get("tools") or []
        names = [tool.get("name", "") for tool in listed]
        # Leaving _gateway_tools unset on failure means the next call retries discovery.
        _gateway_tools = {name.split("___")[-1]: name for name in names if name}
        logger.info(json.dumps({"action": "gateway_catalogue", "tool_count": len(_gateway_tools)}))
    return _gateway_tools.get(tool_name)


def _invoke_via_gateway(tool_name: str, params: dict) -> dict | None:
    """Call a partner tool through the Gateway. None means the Gateway could not serve it."""
    gateway_name = _resolve_gateway_name(tool_name)
    if not gateway_name:
        logger.warning(json.dumps({"action": "gateway_tool_unregistered", "tool": tool_name}))
        return None
    response = _gateway_rpc("tools/call", {"name": gateway_name, "arguments": params})
    result = response.get("result") or {}
    # isError means the Gateway itself rejected the call — most often a ValidationException,
    # because it validates arguments against the registered inputSchema and a direct Lambda
    # invoke does not. Returning None hands the call to the direct path, which is what the
    # caller got before the Gateway was in front of it.
    if result.get("isError"):
        text = (result.get("content") or [{}])[0].get("text", "")
        logger.warning(json.dumps({"action": "gateway_tool_rejected", "tool": tool_name,
                                   "gateway_tool": gateway_name, "error": text[:200]}))
        return None
    content = result.get("content") or []
    if not content:
        return None
    # MCP returns tool output as a JSON string inside content[0].text.
    text = content[0].get("text", "")
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {"error": text} if text else None


def _invoke_direct(tool_name: str, params: dict) -> dict:
    """Invoke the MCP Lambda directly, bypassing the Gateway."""
    global _client
    try:
        if _client is None:
            _client = boto3.client("lambda", region_name=REGION)
        payload = json.dumps({"tool_name": tool_name, "input": params})
        response = _client.invoke(
            FunctionName=MCP_LAMBDA,
            InvocationType="RequestResponse",
            Payload=payload.encode(),
        )
        result = json.loads(response["Payload"].read())
        if not result:
            return {"error": f"MCP tool {tool_name} returned empty response"}
        if "error" in result:
            logger.warning(json.dumps({"action": "mcp_tool_error", "tool": tool_name, "error": result["error"]}))
        logger.info(json.dumps({"action": "mcp_invoke_path", "tool": tool_name, "path": "direct"}))
        return result
    except Exception as e:
        logger.error(json.dumps({"action": "mcp_invoke_error", "tool": tool_name, "error": str(e)}))
        return {"error": f"MCP tool {tool_name} unavailable"}


def invoke_tool(tool_name: str, params: dict | None = None) -> dict:
    """Invoke a partner MCP tool, through the Gateway when one is configured."""
    params = _with_request_identity(tool_name, params or {})
    if GATEWAY_URL:
        try:
            result = _invoke_via_gateway(tool_name, params)
            if result:
                logger.info(json.dumps({"action": "mcp_invoke_path", "tool": tool_name, "path": "gateway"}))
                return result
        except Exception as e:  # noqa: BLE001 - the direct path below is the fallback
            logger.warning(json.dumps({"action": "gateway_invoke_error", "tool": tool_name, "error": str(e)[:200]}))
    return _invoke_direct(tool_name, params)
