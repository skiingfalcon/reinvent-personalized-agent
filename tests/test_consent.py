"""Open Banking consent is a click, never a sentence.

The agent used to decide consent from chat text: "yes, but let me know the weather" connected the
accounts, and one run in six connected without asking at all. Now only POST /consent - called by
the Allow button, with a real login - writes the grant, and connect_open_banking refuses without it.

Like test_chat_deferral.py this is NOT a module specification: it must pass against the starting
tree and every checkpoint. Nothing here invokes a model.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).parent.parent
sys.path.insert(0, str(REPO / "backend" / "api"))

mock_ddb_resource = MagicMock()
mock_ddb_resource.Table.return_value = MagicMock()
test_environment = {
    "AWS_REGION": "us-east-1",
    "STATE_TABLE": "test-sessions",
    "SESSIONS_TABLE": "test-sessions",
    "PROFILES_TABLE": "test-profiles",
    "LISTINGS_TABLE": "test-listings",
}

with patch.dict(os.environ, test_environment):
    with patch("boto3.resource", return_value=mock_ddb_resource):
        import chat as chat_module
        import services.consent as consent_module

        # backend/mcp_server/index.py shares its module name with backend/api/index.py, so it is
        # loaded under its own name rather than through sys.path.
        _spec = importlib.util.spec_from_file_location("mcp_index", REPO / "backend" / "mcp_server" / "index.py")
        mcp_index = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(mcp_index)


class FakeSessions:
    """The sessions table as the MCP server sees it: one item per session, state as a JSON string."""

    def __init__(self, state):
        self.items = {"sess": {"session_id": "sess", "state": json.dumps(state)}}

    def get_item(self, Key):
        item = self.items.get(Key["session_id"])
        return {"Item": item} if item else {}

    def put_item(self, Item):
        self.items[Item["session_id"]] = Item

    def state(self):
        return json.loads(self.items["sess"]["state"])


def _connect_with(state):
    sessions = FakeSessions(state)
    with (
        patch.object(mcp_index.ddb, "Table", return_value=sessions),
        patch.object(
            mcp_index, "_invoke_event", return_value={"affordability": {"max_property": 1}, "readiness": {"score": 80}}
        ) as event,
    ):
        result = mcp_index.tool_connect_open_banking({"session_id": "sess"})
    return result, sessions, event


# --- The tool: no grant, no connection -------------------------------------------------------


def test_the_tool_refuses_without_a_recorded_grant_and_asks_for_the_click():
    result, sessions, event = _connect_with({})
    assert result["status"] == "consent_required"
    assert "Allow" in result["message"]
    # The flag is set by the API Lambda, never by writing state here - see the next test.
    event.assert_called_once_with("request_consent", "sess")


def test_the_tool_never_writes_session_state_itself():
    """Recorded 2026-09-27: right after Reset the session has no item, so writing {"pending_consent"}
    from here created a partial state with no "journey". Every later event - Allow and Reset
    included - then failed with KeyError: 'journey'."""
    sessions = FakeSessions({})
    del sessions.items["sess"]
    put = MagicMock()
    sessions.put_item = put
    with (
        patch.object(mcp_index.ddb, "Table", return_value=sessions),
        patch.object(mcp_index, "_invoke_event", return_value={}),
    ):
        result = mcp_index.tool_connect_open_banking({"session_id": "sess"})
    assert result["status"] == "consent_required"
    put.assert_not_called()


def test_request_consent_sets_the_flag_on_a_complete_state():
    """The API side of it: get_state() supplies the defaults a fresh session needs."""
    import services.simulate as simulate_module

    saved = {}
    fresh = {"journey": {}, "alerts": []}
    with (
        patch.object(simulate_module, "get_state", return_value=fresh),
        patch.object(simulate_module, "save_state", side_effect=lambda s, sid: saved.update(s)),
    ):
        result = simulate_module.handle_simulate({"event": "request_consent"}, "sess")
    assert result["status"] == "processed"
    assert saved["pending_consent"] == "open_banking"
    assert "journey" in saved


def test_new_conversation_clears_the_chat_and_nothing_else():
    """Reset Demo used to be the only way to clear the chat, and it takes the whole demo with it.
    new_conversation drops the transcript and the Runtime session; profile, readiness, properties
    and Life DNA stay."""
    import services.simulate as simulate_module

    saved = {}
    before = {
        "region": "uk",
        "profile": {"id": "sarah"},
        "readiness": {"score": 95},
        "properties": [{"id": "UK-001"}],
        "life_profile": {"attributes": [{"label": "Cafe culture"}]},
        "chat_history": [{"role": "user", "content": [{"text": "Hello"}]}],
        "pending_consent": "open_banking",
    }
    with (
        patch.object(simulate_module, "get_state", return_value=dict(before)),
        patch.object(simulate_module, "save_state", side_effect=lambda s, sid: saved.update(s)),
        patch.object(simulate_module, "_stop_agent_session") as stop,
    ):
        result = simulate_module.handle_simulate({"event": "new_conversation"}, "sess")
    assert result == {"status": "processed", "event": "new_conversation"}
    assert saved["chat_history"] == []
    assert "pending_consent" not in saved
    for key in ("profile", "readiness", "properties", "life_profile"):
        assert saved[key] == before[key], key
    stop.assert_called_once_with("sess", "uk")


def test_the_tool_connects_once_the_grant_is_recorded():
    result, _, event = _connect_with({"consent": {"open_banking": {"granted_at": "2026-09-27T12:00:00Z"}}})
    assert result["status"] == "connected"
    event.assert_called_once_with("connect_open_banking", "sess")


def test_a_recorded_decline_is_not_a_grant():
    result, _, event = _connect_with({"consent": {"open_banking": {"declined_at": "2026-09-27T12:00:00Z"}}})
    assert result["status"] == "consent_required"
    event.assert_called_once_with("request_consent", "sess")


def test_an_already_connected_session_is_not_asked_again():
    """Journey's button or the Simulate page may have connected first; the figures are already there."""
    state = {"affordability": {"max_property": 321700, "income": 58000}, "readiness": {"score": 80}}
    result, sessions, event = _connect_with(state)
    assert result["status"] == "connected"
    assert result["max_property"] == 321700
    assert "pending_consent" not in sessions.state()
    event.assert_not_called()


# --- POST /consent: the only writer of a grant -------------------------------------------------


def _consent(body, state):
    saved = {}
    with (
        patch.object(consent_module, "get_state", return_value=state),
        patch.object(consent_module, "save_state", side_effect=lambda s, sid: saved.update(s)),
        patch.object(
            consent_module, "handle_simulate", return_value={"status": "processed", "proactive_message": {"text": "hi"}}
        ) as simulate,
    ):
        result = consent_module.handle_consent(body, "sess")
    return result, saved, simulate


def test_allow_records_the_grant_clears_the_request_and_connects():
    result, saved, simulate = _consent(
        {"scope": "open_banking", "decision": "allow", "_authenticated": True}, {"pending_consent": "open_banking"}
    )
    assert result["status"] == "connected"
    assert saved["consent"]["open_banking"]["granted_at"]
    assert "pending_consent" not in saved
    simulate.assert_called_once()
    assert simulate.call_args.args[0]["event"] == "connect_open_banking"


def test_not_now_records_the_decline_and_does_not_connect():
    result, saved, simulate = _consent(
        {"scope": "open_banking", "decision": "decline", "_authenticated": True}, {"pending_consent": "open_banking"}
    )
    assert result["status"] == "declined"
    assert saved["consent"]["open_banking"]["declined_at"]
    assert "pending_consent" not in saved
    simulate.assert_not_called()


def test_a_call_without_a_login_cannot_grant():
    """The Lambda also serves internal cookie-session calls (the MCP server). None of them may consent."""
    result, saved, simulate = _consent({"scope": "open_banking", "decision": "allow"}, {})
    assert "error" in result
    assert not saved
    simulate.assert_not_called()


def test_an_unknown_scope_or_decision_is_rejected():
    for body in (
        {"scope": "credit_check", "decision": "allow", "_authenticated": True},
        {"scope": "open_banking", "decision": "maybe", "_authenticated": True},
    ):
        result, saved, _ = _consent(body, {})
        assert "error" in result, body
        assert not saved, body


def test_the_router_sets_the_login_flag_itself():
    """A client cannot smuggle `_authenticated` in the body: index.py overwrites it on every request."""
    source = (REPO / "backend" / "api" / "index.py").read_text()
    assert 'body["_authenticated"] = bool(sub)' in source
    assert '("POST", "/consent"): handle_consent' in source


def test_the_consent_route_is_behind_the_authorizer():
    source = (REPO / "cdk" / "lib" / "apis.ts").read_text()
    assert "['/consent', apigwv2.HttpMethod.POST]" in source


# --- The chat carries the request to the buttons ------------------------------------------------


def test_a_pending_request_rides_on_the_chat_reply():
    request = chat_module._consent_request({"pending_consent": "open_banking", "region_config": {}})
    assert request["scope"] == "open_banking"
    assert chat_module._consent_request({}) is None


def test_the_request_names_the_regions_partner():
    state = {"pending_consent": "open_banking", "region_config": {"partners": {"open_banking": "TrueLayer"}}}
    assert chat_module._consent_request(state)["partner"] == "TrueLayer"


def test_both_transports_carry_it():
    source = (REPO / "backend" / "api" / "chat.py").read_text()
    assert source.count('"consent_request": _consent_request(') == 2


def test_typing_yes_grants_nothing():
    """No code path outside services/consent.py may write a grant; the tool only reads one."""
    import re

    writes = re.compile(r"""["']granted_at["']\s*:|\[["']granted_at["']\]\s*=""")
    for path in (REPO / "backend").rglob("*.py"):
        if "vendor" in path.parts or path.name == "consent.py":
            continue
        assert not writes.search(path.read_text()), path


# --- The reply may not claim a connection the state does not have --------------------------------


def test_a_connected_claim_while_consent_is_pending_is_replaced():
    """Recorded 2026-09-27: after Not now, "ok what now?" got "Connected — I can see your finances now."."""
    pending = {"pending_consent": "open_banking"}
    for claim in (
        "Connected — I can see your finances now. Which school is your kid heading to?",
        "Great, Sarah! I'm connecting your bank accounts now to get a better picture.",
        "I've connected your accounts.",
    ):
        assert chat_module._no_false_connection(claim, pending) == chat_module._NOT_YET_CONNECTED, claim
    assert "Allow" in chat_module._NOT_YET_CONNECTED


def test_an_accurate_reply_is_left_alone():
    pending = {"pending_consent": "open_banking"}
    honest = "To see what you can afford, click Allow on the card below."
    assert chat_module._no_false_connection(honest, pending) == honest
    claim = "Connected — I can see your finances now."
    assert chat_module._no_false_connection(claim, {"affordability": {"max_property": 1}}) == claim


def test_both_transports_apply_the_check():
    source = (REPO / "backend" / "api" / "chat.py").read_text()
    assert source.count("_no_false_connection(agent_text,") == 2


def test_a_claim_after_not_now_is_replaced_too():
    """Recorded 2026-09-27: after Not now, "Now that you've clicked Allow, I can see your financial data"."""
    declined = {"consent": {"open_banking": {"declined_at": "2026-09-27T12:00:00Z"}}}
    claim = "Now that you've clicked Allow, I can see your financial data. Shall I read your spending?"
    corrected = chat_module._no_false_connection(claim, declined)
    assert corrected == chat_module._NOT_CONNECTED
    assert "card below" not in corrected  # no card is showing once they chose Not now


# --- The agent is told what the customer clicked --------------------------------------------------


def test_the_decision_is_left_for_the_next_turn():
    _, saved, _ = _consent({"scope": "open_banking", "decision": "allow", "_authenticated": True}, {})
    assert saved["consent_news"] == "allow"
    _, saved, _ = _consent({"scope": "open_banking", "decision": "decline", "_authenticated": True}, {})
    assert saved["consent_news"] == "decline"


def test_the_next_turn_opens_with_what_was_clicked():
    """Round 2, recorded: after Allow the agent said "there was an issue with connecting"."""
    allow = chat_module._runtime_turn("did you pull my finances?", consent_news="allow")
    assert allow.startswith(chat_module._CONSENT_NEWS["allow"])
    assert "did you pull my finances?" in allow
    decline = chat_module._runtime_turn("ok what now?", consent_news="decline")
    assert decline.startswith(chat_module._CONSENT_NEWS["decline"])
    assert chat_module._runtime_turn("hi").startswith("hi")


def test_the_news_is_used_once():
    saved = {}
    state = {"consent_news": "allow"}
    with patch.object(chat_module, "save_state", side_effect=lambda s, sid: saved.update(s)):
        assert chat_module._take_consent_news(state, "sess") == "allow"
    assert "consent_news" not in saved
    assert chat_module._take_consent_news({}, "sess") is None


def test_an_honest_not_connected_reply_is_not_replaced():
    """Round 1, recorded: matching the bare word "connected" replaced honest replies, so the customer read
    the same fixed sentence four turns running - the repetition the contract exists to prevent."""
    pending = {"pending_consent": "open_banking"}
    for honest in (
        "Your accounts aren't connected yet - click Allow on the card below.",
        "Once connected, I can show you what you can afford.",
        "Your bank accounts are now awaiting your consent. Please click Allow.",
        "They are not connected until you click Allow.",
    ):
        assert chat_module._no_false_connection(honest, pending) == honest, honest
