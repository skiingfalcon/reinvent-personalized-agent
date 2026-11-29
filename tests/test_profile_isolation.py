"""Regression coverage for Runtime profile routing, not AgentCore Memory.

The AgentCore Runtime agent must answer with the ASKING persona's data.

Bug: chat.py's AgentCore payload carried {prompt, session_id, profile_name, context} — profile_name
is a display string, never a lookup key. agent.py's BeforeToolCallEvent hook injected session_id
into every outgoing tool call but nothing that identified the persona. The four Open Banking tools
in mcp_server/index.py (get_open_banking_data, get_readiness_score, get_affordability,
get_credit_report) all do `params.get("profile_id", "sarah")`, so with no way to supply the real
profile id every persona's financial questions were silently answered with Sarah's data.

Fix, in two places:
  1. chat.py's _invoke_agentcore payload now carries "profile_id" (the profile dict's real "id",
     not "profile_name").
  2. agent.py carries a per-request _current_profile_id the same way it already carries
     _current_session_id, and a second hook (_inject_profile_id) injects it — but ONLY into tool
     calls whose Gateway schema declares profile_id (the CDK tool schemas: get_open_banking_data,
     get_readiness_score, get_affordability, get_credit_report). Every other tool's schema omits
     profile_id, so blanket injection (the way session_id is injected everywhere) would staple an
     undeclared argument onto those calls and fail Gateway argument validation.

Nothing here invokes a model. Strands, bedrock_agentcore and mcp are not installed in this
environment (agent.py's own imports assume the AgentCore Runtime), so the pieces of
agent.py needed to exercise the hooks are imported against lightweight stand-in modules injected
into sys.modules — never against a real Agent. The one behaviour under test is a plain dict
mutation (event.tool_use["input"][...]), not model output.
"""

import json
import os
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).parent.parent

# --- chat.py import (same pattern as test_chat_deferral.py) ----------------------------

sys.path.insert(0, str(REPO / "backend" / "api"))

mock_ddb_resource = MagicMock()
mock_ddb_resource.Table.return_value = MagicMock()
test_environment = {
    "AWS_REGION": "us-east-1",
    "STATE_TABLE": "test-sessions",
    "SESSIONS_TABLE": "test-sessions",
    "PROFILES_TABLE": "test-profiles",
}

with patch.dict(os.environ, test_environment):
    with patch("boto3.resource", return_value=mock_ddb_resource):
        import chat as chat_module


# --- agent.py import, against stand-in strands/mcp/bedrock_agentcore modules -----------


def _install_agent_module_stubs():
    """Register minimal stand-ins for agent.py's Runtime-only imports.

    agent.py is a Runtime entrypoint for AgentCore Runtime, not the api Lambda, so its
    dependencies (strands and bedrock_agentcore) are never installed
    here. These stubs exist only so the module can be imported; nothing below fakes model
    behaviour.
    """
    strands_mod = types.ModuleType("strands")

    class _FakeAgent:
        def __init__(self, *args, **kwargs):
            self.system_prompt = kwargs.get("system_prompt", "")
            self.tools = kwargs.get("tools", [])
            self._hooks = []

        def add_hook(self, hook):
            self._hooks.append(hook)

        def __call__(self, *args, **kwargs):
            raise RuntimeError("Strands is not installed - this stub must never be invoked.")

    strands_mod.Agent = _FakeAgent

    strands_tools_mod = types.ModuleType("strands.tools")
    strands_tools_mcp_mod = types.ModuleType("strands.tools.mcp")
    strands_tools_mcp_mod.MCPClient = MagicMock()

    strands_hooks_mod = types.ModuleType("strands.hooks")

    class _FakeBeforeToolCallEvent:
        """Stand-in for strands.hooks.BeforeToolCallEvent — used only as a type hint here."""

    strands_hooks_mod.BeforeToolCallEvent = _FakeBeforeToolCallEvent

    mcp_mod = types.ModuleType("mcp")
    mcp_client_mod = types.ModuleType("mcp.client")
    mcp_streamable_mod = types.ModuleType("mcp.client.streamable_http")
    mcp_streamable_mod.streamable_http_client = MagicMock()

    bedrock_agentcore_mod = types.ModuleType("bedrock_agentcore")

    class _FakeBedrockAgentCoreApp:
        def entrypoint(self, fn):
            return fn

        def run(self):
            pass

    bedrock_agentcore_mod.BedrockAgentCoreApp = _FakeBedrockAgentCoreApp

    stubs = {
        "strands": strands_mod,
        "strands.tools": strands_tools_mod,
        "strands.tools.mcp": strands_tools_mcp_mod,
        "strands.hooks": strands_hooks_mod,
        "mcp": mcp_mod,
        "mcp.client": mcp_client_mod,
        "mcp.client.streamable_http": mcp_streamable_mod,
        "bedrock_agentcore": bedrock_agentcore_mod,
    }
    for name, mod in stubs.items():
        sys.modules[name] = mod


_install_agent_module_stubs()
sys.path.insert(0, str(REPO / "backend" / "agentcore"))
import agent as agent_module  # noqa: E402  (import must follow stub installation above)

# --- 1. chat.py's AgentCore payload must carry the real profile id ---------------------


def test_invoke_agentcore_payload_carries_profile_id():
    """The payload sent to the AgentCore Runtime must identify WHICH persona is asking."""
    profile = {"id": "liam", "short_name": "Liam", "situation": "buyer"}
    state = {"region": "uk", "region_config": {}}

    agentcore_client = MagicMock()
    agentcore_client.invoke_agent_runtime.return_value = {
        "response": MagicMock(read=lambda: json.dumps({"result": "ok"}).encode())
    }

    with patch("chat.boto3.client", return_value=agentcore_client):
        chat_module._invoke_agentcore("What can I afford?", "session-1", profile, state)

    sent_payload = json.loads(agentcore_client.invoke_agent_runtime.call_args.kwargs["payload"])
    assert sent_payload["profile_id"] == "liam"
    # profile_name stays a display string — profile_id is the lookup key, not a replacement for it.
    assert sent_payload["profile_name"] == "Liam"


def test_invoke_agentcore_payload_defaults_profile_id_to_sarah():
    """No profile on the state must not silently omit profile_id — it should fall back like
    every other default in this payload does."""
    profile = {"short_name": "there"}
    state = {"region": "uk", "region_config": {}}

    agentcore_client = MagicMock()
    agentcore_client.invoke_agent_runtime.return_value = {
        "response": MagicMock(read=lambda: json.dumps({"result": "ok"}).encode())
    }

    with patch("chat.boto3.client", return_value=agentcore_client):
        chat_module._invoke_agentcore("hello", "session-2", profile, state)

    sent_payload = json.loads(agentcore_client.invoke_agent_runtime.call_args.kwargs["payload"])
    assert sent_payload["profile_id"] == "sarah"


# --- 2. agent.py's hook must inject the right profile_id, and only where the schema allows it --


def test_inject_profile_id_hook_writes_value_for_open_banking_tools():
    """Tools that declare profile_id in their Gateway schema must receive the asking persona's id."""
    agent_module._current_profile_id = "wei"
    for tool_name in (
        "openBanking___get_open_banking_data",
        "openBanking___get_readiness_score",
        "openBanking___get_affordability",
        "credit___get_credit_report",
    ):
        event = types.SimpleNamespace(tool_use={"name": tool_name, "input": {}, "toolUseId": "t1"})
        agent_module._inject_profile_id(event)
        assert event.tool_use["input"].get("profile_id") == "wei", tool_name


def test_inject_profile_id_hook_skips_tools_without_profile_id_in_schema():
    """Tools whose Gateway schema does NOT declare profile_id must not receive it — an undeclared
    argument fails Gateway argument validation, trading a wrong-data bug for a broken-tool bug."""
    agent_module._current_profile_id = "wei"
    for tool_name in (
        "session___update_session",
        "session___connect_open_banking",
        "session___build_life_profile",
        "session___pull_suburb_data",
        "session___pull_properties",
        "property___search_property_listings",
        "valuation___get_property_valuation",
        "title___check_title",
        "insurance___get_insurance_quotes",
        "walkTimes___get_walk_times",
    ):
        event = types.SimpleNamespace(tool_use={"name": tool_name, "input": {}, "toolUseId": "t1"})
        agent_module._inject_profile_id(event)
        assert "profile_id" not in event.tool_use["input"], tool_name


def test_invoke_carries_profile_id_into_the_hook():
    """invoke() must set _current_profile_id from the payload before the agent runs, exactly
    like it already does for _current_session_id."""
    fake_agent = MagicMock()
    fake_agent.return_value = "some response text"
    agent_module._get_agent = lambda *a, **k: fake_agent

    agent_module.invoke({"prompt": "hi", "session_id": "s-1", "profile_id": "marcus", "context": {}}, None)

    assert agent_module._current_profile_id == "marcus"
