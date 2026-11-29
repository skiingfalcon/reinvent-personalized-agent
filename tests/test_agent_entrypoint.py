"""Tests for the AgentCore Runtime entry point.

The Runtime is the taught path for Modules 2 and 3, so the contract between agent.py and
personal_banker.py is worth pinning: agent.py must hand over the Gateway client and its own
system prompt, and must never overwrite the orchestrator's prompt once the participant has
wired the specialists up.

Imported with strands and bedrock_agentcore stubbed, because neither is installed locally and
neither is needed to check the wiring.
"""

import json
import logging
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

REPO = Path(__file__).parent.parent


@pytest.fixture
def agent_module(monkeypatch):
    """Import backend/agentcore/agent.py with its Runtime-only dependencies stubbed.

    Neither `strands` nor `bedrock_agentcore` is installed in this environment (they ship pre-baked into the
    Runtime artifact, not into the workshop's local Python), so agent.py's hard imports of
    strands.tools.mcp.MCPClient, strands.hooks.BeforeToolCallEvent and
    mcp.client.streamable_http.streamable_http_client need stand-ins too, alongside
    bedrock_agentcore. None of the three needs real behaviour to check the wiring below - the
    tests that build a real agent replace build_banker() with a spy instead of calling through.

    `import agent` pulls in agents.personal_banker and, through it, every specialist plus
    partners/intelligence/config - none of which monkeypatch's setitem/delitem tracks, only the
    handful of keys stubbed below. Left behind, those real modules leak into sys.modules for the
    rest of the pytest session: this repo already has one known class of exactly this bug
    (module-scope boto3 patches surviving across files), and this file sorts alphabetically
    before every other test file that also imports agents.personal_banker. Snapshotting
    sys.modules before the import and dropping everything new afterward keeps this fixture from
    adding a second instance of that bug.
    """
    before_modules = set(sys.modules)

    monkeypatch.syspath_prepend(str(REPO / "backend" / "agentcore"))
    monkeypatch.syspath_prepend(str(REPO / "backend" / "api"))

    fake_core = types.ModuleType("bedrock_agentcore")
    fake_core.BedrockAgentCoreApp = lambda: types.SimpleNamespace(entrypoint=lambda fn: fn, run=lambda: None)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore", fake_core)

    fake_strands_tools_mcp = types.ModuleType("strands.tools.mcp")
    fake_strands_tools_mcp.MCPClient = MagicMock
    fake_strands_hooks = types.ModuleType("strands.hooks")
    fake_strands_hooks.BeforeToolCallEvent = object
    monkeypatch.setitem(sys.modules, "strands", types.ModuleType("strands"))
    monkeypatch.setitem(sys.modules, "strands.tools", types.ModuleType("strands.tools"))
    monkeypatch.setitem(sys.modules, "strands.tools.mcp", fake_strands_tools_mcp)
    monkeypatch.setitem(sys.modules, "strands.hooks", fake_strands_hooks)

    fake_mcp_streamable = types.ModuleType("mcp.client.streamable_http")
    fake_mcp_streamable.streamable_http_client = MagicMock()
    monkeypatch.setitem(sys.modules, "mcp", types.ModuleType("mcp"))
    monkeypatch.setitem(sys.modules, "mcp.client", types.ModuleType("mcp.client"))
    monkeypatch.setitem(sys.modules, "mcp.client.streamable_http", fake_mcp_streamable)

    monkeypatch.delitem(sys.modules, "agent", raising=False)

    with patch("boto3.resource", return_value=MagicMock()):
        import agent as module

    yield module

    for name in set(sys.modules) - before_modules:
        del sys.modules[name]


def test_agent_is_built_by_personal_banker(agent_module):
    """One copy of the orchestrator, built here rather than duplicated."""
    import agents.personal_banker as banker_module

    captured = {}

    def spy(readiness=100, mcp_client=None, monolith_prompt=""):
        captured.update(readiness=readiness, mcp_client=mcp_client, monolith_prompt=monolith_prompt)
        return MagicMock(system_prompt=monolith_prompt)

    with patch.object(banker_module, "build_banker", spy):
        agent_module._reset_agent()
        agent_module._get_agent(readiness=95)

    assert captured["readiness"] == 95
    assert captured["mcp_client"] is not None
    assert captured["monolith_prompt"] == agent_module.SYSTEM_PROMPT


def test_region_context_never_overwrites_the_orchestrator_prompt(agent_module):
    """After Module 3.4 the prompt belongs to the orchestrator. Overwriting it un-does the
    exercise silently: the specialists stay wired but the model is told it is a monolith.
    """
    import agents.personal_banker as banker_module

    orchestrator = MagicMock()
    orchestrator.system_prompt = banker_module.BANKER_PROMPT
    orchestrator.return_value = "delegated answer"

    with patch.object(agent_module, "_get_agent", return_value=orchestrator):
        agent_module.invoke({"prompt": "Show me houses", "readiness": 95}, None)

    assert orchestrator.system_prompt is banker_module.BANKER_PROMPT


def test_region_context_is_refreshed_on_the_monolith_prompt(agent_module):
    """Before 3.4 the region facts must still reach the turn - Module 2 depends on it."""
    monolith = MagicMock()
    monolith.system_prompt = agent_module.SYSTEM_PROMPT
    monolith.return_value = "monolith answer"

    with patch.object(agent_module, "_get_agent", return_value=monolith):
        agent_module.invoke({"prompt": "What can I afford?", "context": {"region": "uk", "max_budget": 321700}}, None)

    assert monolith.system_prompt != agent_module.SYSTEM_PROMPT
    assert monolith.system_prompt.startswith(agent_module.SYSTEM_PROMPT)
    assert "321,700" in monolith.system_prompt


@pytest.mark.parametrize(
    "question",
    [
        "Find houses within walking distance of the school",
        "Which homes are walkable to the station?",
    ],
)
def test_monolith_does_not_claim_walkability_without_a_registered_tool(agent_module, question):
    """A nearby school name cannot prove a walking distance in Module 2's before turn."""
    monolith = MagicMock(system_prompt=agent_module.SYSTEM_PROMPT)
    monolith.tool_names = ["property___search_property_listings", "session___pull_suburb_data"]
    monolith.return_value = "Clifton and Redland are within walking distance."

    with patch.object(agent_module, "_get_agent", return_value=monolith):
        result = agent_module.invoke({"prompt": question, "session_id": "before-walk"}, None)

    monolith.assert_not_called()
    assert "can't measure exact walking times" in result["result"]
    assert "Clifton" not in result["result"]
    assert result["session_id"] == "before-walk"


def test_registered_walk_tool_reaches_the_model(agent_module):
    """Registration must unlock measurement without a code change or a new question."""
    monolith = MagicMock(system_prompt=agent_module.SYSTEM_PROMPT)
    monolith.tool_names = ["property___search_property_listings", "walkTimes___get_walk_times"]
    monolith.return_value = "UK-001: 18 minutes to its nearest school, beyond the 15-minute threshold."

    with patch.object(agent_module, "_get_agent", return_value=monolith):
        result = agent_module.invoke({"prompt": "Find houses within walking distance of the school"}, None)

    monolith.assert_called_once()
    assert result["result"] == monolith.return_value


def test_walk_guard_does_not_block_the_property_specialist(agent_module):
    """After Module 3, the orchestrator reaches walking data through its specialist."""
    orchestrator = MagicMock(system_prompt=agent_module.BANKER_PROMPT)
    orchestrator.tool_names = ["dream_agent", "property_agent"]
    orchestrator.return_value = "The Property specialist measured a 12-minute school walk."

    with patch.object(agent_module, "_get_agent", return_value=orchestrator):
        result = agent_module.invoke({"prompt": "Find houses within walking distance of the school"}, None)

    orchestrator.assert_called_once()
    assert result["result"] == orchestrator.return_value


@pytest.mark.parametrize("tool_names", [None, ["property___search_property_listings"]])
def test_walk_guard_leaves_other_questions_and_unknown_toolsets_alone(agent_module, tool_names):
    monolith = MagicMock(system_prompt=agent_module.SYSTEM_PROMPT)
    monolith.tool_names = tool_names
    monolith.return_value = "Your indicative borrowing ceiling is £261,000."
    question = (
        "Find houses within walking distance of the school" if tool_names is None else "Walk me through my budget"
    )

    with patch.object(agent_module, "_get_agent", return_value=monolith):
        result = agent_module.invoke({"prompt": question}, None)

    monolith.assert_called_once()
    assert result["result"] == monolith.return_value


def test_session_id_is_not_injected_into_specialist_calls(agent_module):
    """A specialist tool takes (question, customer_id). Injecting session_id into it makes an
    unexpected argument out of a hook written for Gateway-qualified MCP tools.
    """
    specialist_call = {"name": "property_agent", "input": {"question": "q", "customer_id": "sarah"}}
    agent_module._inject_session_id(MagicMock(tool_use=specialist_call))
    assert "session_id" not in specialist_call["input"]

    gateway_call = {"name": "walkTimes___get_walk_times", "input": {}}
    agent_module._inject_session_id(MagicMock(tool_use=gateway_call))
    assert gateway_call["input"]["session_id"] == agent_module._current_session_id


def test_warmup_resets_the_cached_agent(agent_module):
    """A Gateway target registered after the Runtime started is invisible to a cached MCP
    client. The frontend pings /warmup on load, so reloading the page after deploy is the
    documented way back - which only works if warmup rebuilds rather than returns the cache.
    """
    with patch.object(agent_module, "_reset_agent") as reset:
        with patch.object(agent_module, "_get_agent", return_value=MagicMock()):
            result = agent_module.invoke({"type": "warmup"}, None)
    reset.assert_called_once()
    assert result["status"] == "warm"


def test_explicit_reset_payload_is_accepted(agent_module):
    with patch.object(agent_module, "_reset_agent") as reset:
        result = agent_module.invoke({"type": "reset"}, None)
    reset.assert_called_once()
    assert result["status"] == "reset"


def test_invoke_threads_readiness_into_get_agent(agent_module):
    """Task 3 added `readiness` to the payload for exactly this hop. Dropping the second
    positional argument here would leave every session on _get_agent's default band (readiness
    100) regardless of what chat.py actually sends - route()'s gating would never engage.
    """
    agent = MagicMock()
    agent.system_prompt = agent_module.BANKER_PROMPT
    agent.return_value = "ok"

    with patch.object(agent_module, "_get_agent", return_value=agent) as get_agent:
        agent_module.invoke({"prompt": "What's next?", "readiness": 55}, None)

    get_agent.assert_called_once_with(None, 55)


def test_banker_context_reaches_the_turn_via_brief(agent_module):
    """banker_context must actually pass through _brief() onto the turn the agent is asked -
    if that call were dropped in favour of the bare prompt, the specialists would be guessing
    at a budget ceiling chat.py already computed and sent.
    """
    agent = MagicMock()
    agent.system_prompt = agent_module.BANKER_PROMPT
    agent.return_value = "ok"

    with patch.object(agent_module, "_get_agent", return_value=agent):
        agent_module.invoke(
            {
                "prompt": "Show me houses",
                "profile_id": "sarah",
                "banker_context": {"budget_ceiling": 300000, "currency": "£"},
            },
            None,
        )

    turn = agent.call_args[0][0]
    assert turn.startswith("[customer:sarah]")
    assert "300000" in turn


def test_memory_recall_bypasses_the_runtime_model(agent_module):
    """The Runtime must not merge durable memory with stale session constraints."""
    import agents.personal_banker as banker_module

    with patch.object(agent_module, "_get_agent") as get_agent:
        result = agent_module.invoke(
            {
                "prompt": "What home requirements do you remember for me?",
                "customer_prompt": "What home requirements do you remember for me?",
                "session_id": "session-sarah",
                "banker_context": {
                    "remembered_preferences": [
                        "Needs a proper garden for a Labrador",
                    ],
                    "constraints": [{"label": "Garden would be nice"}],
                },
            },
            None,
        )

    get_agent.assert_not_called()
    assert result["session_id"] == "session-sarah"
    assert "proper garden for a Labrador" in result["result"]
    assert "Garden would be nice" not in result["result"]
    assert banker_module.is_memory_recall(
        "What home requirements do you remember for me?"
    )


def test_log_tool_call_hook_is_registered_and_logs_both_shapes(agent_module, caplog):
    """Module 3's verification page tells participants to read this hook's output out of
    CloudWatch. None of the other tests would notice if the hook were dropped from add_hook, or
    if its body were emptied out - they only check the *other* two hooks' effects. This test
    pins both: that _log_tool_call is one of the three hooks build_banker's agent gets, and what
    it actually emits for a Gateway tool versus a specialist.
    """
    registered = []

    def fake_build_banker(readiness=100, mcp_client=None, monolith_prompt=""):
        built = MagicMock()
        built.system_prompt = monolith_prompt
        built.add_hook = registered.append
        return built

    with patch.object(agent_module.personal_banker, "build_banker", fake_build_banker):
        agent_module._reset_agent()
        agent_module._get_agent()

    assert agent_module._inject_session_id in registered
    assert agent_module._inject_profile_id in registered
    assert agent_module._log_tool_call in registered

    with caplog.at_level(logging.INFO, logger="housing-agent"):
        agent_module._log_tool_call(MagicMock(tool_use={"name": "walkTimes___get_walk_times", "input": {}}))
        agent_module._log_tool_call(MagicMock(tool_use={"name": "property_agent", "input": {}}))

    gateway_line, specialist_line = (json.loads(m) for m in caplog.messages[-2:])
    assert gateway_line["kind"] == "gateway_tool"
    assert gateway_line["tool"] == "walkTimes___get_walk_times"
    assert specialist_line["kind"] == "specialist"
    assert specialist_line["tool"] == "property_agent"


def test_readiness_zero_survives_to_build_banker(agent_module):
    """A genuine 0 (no Open Banking score yet - chat.py sends this deliberately) must reach
    build_banker as 0, not 100. 0 is falsy in Python, so `payload.get("readiness") or 100` would
    silently swap a real 0 for the fully-qualified band - use a real zero here, not a low but
    truthy number, or the `or` bug would pass unnoticed.
    """
    import agents.personal_banker as banker_module

    captured = {}

    def spy(readiness=100, mcp_client=None, monolith_prompt=""):
        captured["readiness"] = readiness
        return MagicMock(system_prompt=monolith_prompt)

    with patch.object(banker_module, "build_banker", spy):
        agent_module._reset_agent()
        agent_module.invoke({"prompt": "hi", "readiness": 0}, None)

    assert captured["readiness"] == 0


class _FakeAgent:
    """A minimal stand-in with exactly the surface _get_agent's carry-over logic inspects:
    system_prompt, tool_names (explicit, so the test controls it - unlike a bare MagicMock, whose
    auto-vivified .tool_names would iterate as an empty list and silently look like a match), and
    an add_hook the try block always calls, needed on both the try and except construction paths.
    """

    def __init__(self, tool_names, system_prompt=""):
        self.system_prompt = system_prompt
        self.tool_names = tool_names
        self.messages = []

    def add_hook(self, hook):
        pass


def test_get_agent_preserves_messages_across_a_band_change(agent_module):
    """The cache key correctly includes the readiness band (tools are bound at construction), but
    the rebuild that follows must not throw away the conversation when it does not have to. This
    is the finding's own case: before Module 3.4 the Runtime is in monolith mode, where tools
    are [mcp_client] in every band, so a band-triggered rebuild changes nothing about the toolset
    and is otherwise pure loss.
    """
    import agents.personal_banker as banker_module

    built = []

    def spy(readiness=100, mcp_client=None, monolith_prompt=""):
        agent = _FakeAgent(tool_names=["mcp_client"], system_prompt=monolith_prompt)
        built.append(agent)
        return agent

    with patch.object(banker_module, "build_banker", spy):
        agent_module._reset_agent()
        agent_module._get_agent(readiness=10)  # band 0 - first build, nothing to carry
        built[0].messages = ["turn one", "turn two"]
        agent_module._get_agent(readiness=55)  # crosses into band 1 - forces a rebuild, same toolset

    assert len(built) == 2, "a band crossing must still force exactly one rebuild"
    assert built[1].messages == ["turn one", "turn two"]


def test_get_agent_drops_messages_when_the_toolset_changes(agent_module):
    """After Module 3.4 a band change genuinely changes the toolset. Dream remains available,
    while the qualified band drops PFM and adds Discover and Property. History naming a tool the
    rebuilt agent no longer declares risks Bedrock Converse rejecting the turn outright, so this
    must drop the history rather than carry it - the lost history here is inherent to Strands
    binding tools at construction, not a defect to paper over.
    """
    import agents.personal_banker as banker_module

    built = []

    def spy(readiness=100, mcp_client=None, monolith_prompt=""):
        names = (
            ["dream_agent", "pfm_agent", "finance_agent"]
            if readiness < banker_module.READINESS_QUALIFIED
            else ["dream_agent", "finance_agent", "discover_agent", "property_agent"]
        )
        agent = _FakeAgent(tool_names=names, system_prompt=monolith_prompt)
        built.append(agent)
        return agent

    with patch.object(banker_module, "build_banker", spy):
        agent_module._reset_agent()
        agent_module._get_agent(readiness=55)  # band 1
        built[0].messages = ["turn one", "turn two"]
        agent_module._get_agent(readiness=80)  # band 2 - toolset changes

    assert len(built) == 2
    assert built[1].messages == [], "a changed toolset must drop the carried history, not risk a rejected turn"


def test_get_agent_drops_messages_when_the_toolset_cannot_be_determined(agent_module):
    """Unknown must mean "don't carry", not "probably fine". An agent with neither tool_names
    nor .tools - a case _tool_names can genuinely not answer - must drop rather than guess.
    """
    import agents.personal_banker as banker_module

    class OpaqueAgent:
        """No tool_names, no .tools: mirrors an object _tool_names cannot inspect at all."""

        def __init__(self, system_prompt=""):
            self.system_prompt = system_prompt
            self.messages = []

        def add_hook(self, hook):
            pass

    built = []

    def spy(readiness=100, mcp_client=None, monolith_prompt=""):
        agent = OpaqueAgent(system_prompt=monolith_prompt)
        built.append(agent)
        return agent

    with patch.object(banker_module, "build_banker", spy):
        agent_module._reset_agent()
        agent_module._get_agent(readiness=10)
        built[0].messages = ["turn one", "turn two"]
        agent_module._get_agent(readiness=55)  # forces a rebuild; neither side's toolset is knowable

    assert len(built) == 2
    assert built[1].messages == [], "an undeterminable toolset must drop the carried history"


def test_get_agent_first_build_has_nothing_to_carry(agent_module):
    """A first build (no prior cached agent) must not fail just because there is no history yet
    to carry over.
    """
    import agents.personal_banker as banker_module

    def spy(readiness=100, mcp_client=None, monolith_prompt=""):
        agent = MagicMock()
        agent.system_prompt = monolith_prompt
        return agent

    with patch.object(banker_module, "build_banker", spy):
        agent_module._reset_agent()
        agent = agent_module._get_agent(readiness=10)

    assert agent is not None


def test_get_agent_missing_messages_attribute_is_a_no_op(agent_module):
    """_runtime.py's fake Agent (used whenever Strands is absent, i.e. under these unit tests)
    has no .messages attribute at all. A rebuild must not raise just because the outgoing agent
    cannot report history - a failure to carry it over must be silent, never break the request.
    """
    import agents.personal_banker as banker_module

    class NoMessagesAgent:
        def __init__(self, system_prompt):
            self.system_prompt = system_prompt

        def add_hook(self, hook):
            pass

    built = []

    def spy(readiness=100, mcp_client=None, monolith_prompt=""):
        agent = NoMessagesAgent(monolith_prompt)
        built.append(agent)
        return agent

    with patch.object(banker_module, "build_banker", spy):
        agent_module._reset_agent()
        agent_module._get_agent(readiness=10)
        agent_module._get_agent(readiness=55)  # forces a rebuild against an agent with no .messages

    assert len(built) == 2


def test_warmup_threads_the_sessions_readiness_into_get_agent(agent_module):
    """Warmup must pin the band the participant will actually land in. Defaulting to readiness
    100 (band 2) leaves every persona below readiness 70 - Emma sits at 55 - rebuilding on their
    first real message, immediately after the warmup whose whole purpose was to avoid exactly
    that.
    """
    with patch.object(agent_module, "_reset_agent"):
        with patch.object(agent_module, "_get_agent", return_value=MagicMock()) as get_agent:
            agent_module.invoke({"type": "warmup", "readiness": 55}, None)

    get_agent.assert_called_once_with(readiness=55)


def test_warmup_readiness_defaults_to_100_when_absent(agent_module):
    """An old Lambda that has not been redeployed with the warmup readiness field sends no
    readiness at all; that must still warm band 2, matching today's behaviour, not silently drop
    to band 0 - the same None-means-100 handling the normal path already uses.
    """
    with patch.object(agent_module, "_reset_agent"):
        with patch.object(agent_module, "_get_agent", return_value=MagicMock()) as get_agent:
            agent_module.invoke({"type": "warmup"}, None)

    get_agent.assert_called_once_with(readiness=100)


def test_get_agent_rebuilds_only_on_readiness_band_change(agent_module):
    """The cache key is the readiness *band*, not the raw score and not the model alone. Drives
    four turns - 10, 30, 55, 60 - where 10→30 and 55→60 stay within a route() band (no rebuild
    expected) and 30→55 crosses READINESS_EXPLORING (a rebuild is required, since a Strands
    agent's tools are bound at construction). Counting build_banker calls pins both halves at
    once: a regression to comparing only the model, or to caching on the raw score instead of
    the band, would change this count rather than leave it green.
    """
    import agents.personal_banker as banker_module

    calls = []

    def spy(readiness=100, mcp_client=None, monolith_prompt=""):
        calls.append(readiness)
        return MagicMock(system_prompt=monolith_prompt)

    with patch.object(banker_module, "build_banker", spy):
        agent_module._reset_agent()
        for readiness in (10, 30, 55, 60):
            agent_module.invoke({"prompt": "hi", "readiness": readiness}, None)

    assert calls == [10, 55]


# --- A malformed tool call must not poison the session ---------------------------------------
#
# Recorded 2026-09-27 12:31: Nova emitted a toolUse whose input was not a JSON object. Converse
# rejected the history ("messages.1.content.1.toolUse.input is invalid"), and because the broken
# call stayed in the Runtime session's history, every later turn failed the same way in 0.1s -
# silently, because chat.py answered from its fallback. Only Reset Demo recovered it.

HISTORY_REJECTED = (
    "An error occurred (ValidationException) when calling the ConverseStream operation: The format of the"
    " value at messages.1.content.1.toolUse.input is invalid. Provide a json object for the field and try again."
)


def _user(text):
    return {"role": "user", "content": [{"text": text}]}


def _tool_call(tool_input, tool_use_id="t1"):
    return {
        "role": "assistant",
        "content": [{"text": "one moment"}, {"toolUse": {"toolUseId": tool_use_id, "name": "x", "input": tool_input}}],
    }


def _tool_result(tool_use_id="t1"):
    return {"role": "user", "content": [{"toolResult": {"toolUseId": tool_use_id, "content": [{"text": "{}"}]}}]}


class FakeAgent:
    """Just enough of a Strands Agent: a system prompt, a real messages list, and a call."""

    def __init__(self, agent_module, behaviour):
        self.system_prompt = agent_module.BANKER_PROMPT
        self.messages = []
        self.calls = []
        self._behaviour = behaviour

    def __call__(self, turn):
        self.calls.append(turn)
        return self._behaviour(self, turn)


def test_history_is_cut_at_the_first_malformed_tool_call(agent_module):
    good = [_user("hi"), {"role": "assistant", "content": [{"text": "Hello"}]}]
    messages = good + [_user("budget?"), _tool_call("not an object"), _tool_result(), _user("and?")]
    dropped = agent_module._clean_history(messages)
    assert messages == good
    assert dropped == 4


def test_a_valid_history_is_left_alone(agent_module):
    messages = [_user("hi"), _tool_call({"session_id": "s"}), _tool_result()]
    before = list(messages)
    assert agent_module._clean_history(messages) == 0
    assert messages == before


def test_a_poisoned_history_is_cleaned_before_the_turn(agent_module):
    """The 12:31 session: the bad call is already there when the next message arrives."""
    seen = {}

    def answer(agent, turn):
        seen["history"] = list(agent.messages)
        return "Hello Sarah!"

    agent = FakeAgent(agent_module, answer)
    agent.messages = [_user("hi"), _tool_call(""), _tool_result()]
    with patch.object(agent_module, "_get_agent", return_value=agent):
        result = agent_module.invoke({"prompt": "hi"}, None)
    assert result["result"] == "Hello Sarah!"
    assert seen["history"] == []


def test_a_turn_that_poisons_itself_is_retried_once_on_a_clean_history(agent_module):
    """The bad call can also be made DURING the turn, which is how the 12:31 session broke."""

    def poison_then_answer(agent, turn):
        if len(agent.calls) == 1:
            agent.messages += [_user(turn), _tool_call("[]"), _tool_result()]
            raise RuntimeError(HISTORY_REJECTED)
        return "Hello Sarah!"

    agent = FakeAgent(agent_module, poison_then_answer)
    with patch.object(agent_module, "_get_agent", return_value=agent):
        result = agent_module.invoke({"prompt": "hi"}, None)
    assert result["result"] == "Hello Sarah!"
    assert len(agent.calls) == 2
    assert agent.messages == []


def test_a_second_rejection_is_raised_but_leaves_the_session_clean(agent_module):
    """One retry, not a loop. chat.py falls back for this turn; the NEXT turn must still work."""

    def always_poison(agent, turn):
        agent.messages += [_user(turn), _tool_call("bad")]
        raise RuntimeError(HISTORY_REJECTED)

    agent = FakeAgent(agent_module, always_poison)
    with patch.object(agent_module, "_get_agent", return_value=agent):
        with pytest.raises(RuntimeError):
            agent_module.invoke({"prompt": "hi"}, None)
    assert len(agent.calls) == 2
    assert agent.messages == []


def test_other_errors_are_not_retried(agent_module):
    def throttled(agent, turn):
        raise RuntimeError("ThrottlingException: Too many requests")

    agent = FakeAgent(agent_module, throttled)
    with patch.object(agent_module, "_get_agent", return_value=agent):
        with pytest.raises(RuntimeError, match="Throttling"):
            agent_module.invoke({"prompt": "hi"}, None)
    assert len(agent.calls) == 1


def _catalogue_agent(names):
    agent = MagicMock(system_prompt="")
    agent.tool_names = list(names)
    agent.messages = [{"role": "user", "content": [{"text": "earlier turn"}]}]
    return agent


def test_a_new_gateway_target_rebuilds_the_cached_agent(agent_module):
    """Module 2 registers walkTimes against a Runtime whose agent is already built and cached.

    A Strands agent lists an MCPClient's tools once, at construction, so without a rebuild the new
    target stays invisible until the microVM goes idle - the 2026-10-04 dry run asked the walk
    question after registering the target and the agent never called it.
    """
    import agents.personal_banker as banker_module

    built = [_catalogue_agent(["search_property_listings"]), _catalogue_agent(["search_property_listings", "walkTimes___get_walk_times"])]
    catalogues = iter([(("property", "t1"),), (("property", "t1"), ("walkTimes", "t2"))])

    with patch.object(banker_module, "build_banker", side_effect=built), patch.object(
        agent_module, "_gateway_catalogue", side_effect=lambda: next(catalogues)
    ):
        agent_module._reset_agent()
        first = agent_module._get_agent(readiness=95)
        agent_module._catalogue_checked_at = 0.0
        second = agent_module._get_agent(readiness=95)

    assert first is built[0]
    assert second is built[1]
    # Not carried: Module 2 asks the identical question again after registering the target, and a
    # model holding its own earlier answer repeats it instead of calling the new tool (dry run,
    # 2026-10-05). Sarah's facts survive anyway - _brief() renders them from session state.
    assert second.messages is not built[0].messages


def test_an_unchanged_or_unreadable_catalogue_keeps_the_cached_agent(agent_module):
    """The catalogue check must never cost a participant their agent or their history."""
    import agents.personal_banker as banker_module

    built = [_catalogue_agent(["search_property_listings"])]
    catalogues = iter([(("property", "t1"),), (("property", "t1"),), None])

    with patch.object(banker_module, "build_banker", side_effect=built), patch.object(
        agent_module, "_gateway_catalogue", side_effect=lambda: next(catalogues)
    ):
        agent_module._reset_agent()
        first = agent_module._get_agent(readiness=95)
        for _ in range(2):
            agent_module._catalogue_checked_at = 0.0
            assert agent_module._get_agent(readiness=95) is first


def _tool_event(name):
    return types.SimpleNamespace(tool_use={"name": name}, cancel_tool=False)


def test_a_turn_cannot_loop_on_one_tool(agent_module):
    """2026-10-05, build c6c9b9fa: before walkTimes existed, Module 2's question made the agent
    alternate pull_properties and pull_suburb_data every two seconds until the request died at 30 s.
    A per-turn budget cancels the fourth call to the same tool and tells the model to answer."""
    agent_module._reset_tool_budget()
    events = [_tool_event("session___pull_properties") for _ in range(4)]
    for event in events:
        agent_module._enforce_tool_budget(event)
    assert [bool(e.cancel_tool) for e in events] == [False, False, False, True]
    assert "answer" in events[-1].cancel_tool


def test_walk_measurement_stops_at_five_homes(agent_module):
    """The prompt asked for five and the model made 21 calls; the cap has to live in code."""
    agent_module._reset_tool_budget()
    events = [_tool_event("walkTimes___get_walk_times") for _ in range(6)]
    for event in events:
        agent_module._enforce_tool_budget(event)
    assert [bool(e.cancel_tool) for e in events] == [False] * 5 + [True]


def test_the_budget_resets_for_every_customer_turn(agent_module):
    agent_module._reset_tool_budget()
    for _ in range(3):
        agent_module._enforce_tool_budget(_tool_event("session___pull_properties"))
    agent_module._reset_tool_budget()
    event = _tool_event("session___pull_properties")
    agent_module._enforce_tool_budget(event)
    assert not event.cancel_tool
