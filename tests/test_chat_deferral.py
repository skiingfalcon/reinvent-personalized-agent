"""Tests for the plumbing Module 2's before/after depends on, and the chip that drives it.

Unlike test_routing.py, this suite is NOT a module specification: it must pass against the
participant's starting tree AND against every checkpoint. It covers the suggestion chip, the
copy shared with the frontend, the measurement reminder carried on the user's turn, and the
mode dot - none of which any exercise rewrites.

The orchestrator's deferral to the Gateway, which this file was originally named for, no
longer exists: chat.py asks the AgentCore Runtime first, so there is nothing to defer to.
test_lambda_orchestrator_answers_when_the_runtime_is_unavailable below is what replaced it.

Nothing here invokes a model. The one test that touches ask() replaces the Agent it would
have built.
"""

import os
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).parent.parent
sys.path.insert(0, str(REPO / "backend" / "api"))

# config.py creates its DynamoDB resource at import time.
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
        import agents.personal_banker as banker_module


# --- The orchestrator answers, or raises. It never answers with nothing. -----------------

def test_ask_returns_whatever_the_agent_said():
    """ask() has no deferral path left: one question in, one answer out."""
    built = MagicMock()
    built.return_value = "You could borrow about 400,000."
    with patch.object(banker_module, "Agent", return_value=built):
        answer = banker_module.ask("How much home can I afford?", "sarah")
    assert answer == "You could borrow about 400,000."


# --- Layer 3: the suggestion chip -------------------------------------------------------

def test_chip_offered_once_areas_are_scored():
    state = {"readiness": {"score": 80}, "life_profile": {"priorities": ["schools"]}, "suburbs": [{"name": "Keynsham"}]}
    assert chat_module.WALK_QUESTION in chat_module._get_suggestions(state, "")


def test_chip_withdrawn_once_homes_are_shortlisted():
    state = {
        "readiness": {"score": 80},
        "life_profile": {"priorities": ["schools"]},
        "suburbs": [{"name": "Keynsham"}],
        "properties": [{"id": "L1"}],
    }
    assert chat_module.WALK_QUESTION not in chat_module._get_suggestions(state, "")


def test_walk_question_matches_the_frontend_copy():
    """One reworded copy and Module 2's before/after stops being the same question."""
    source = (REPO / "frontend" / "src" / "components" / "ChatPopup.jsx").read_text()
    found = re.search(r"WALK_QUESTION\s*=\s*['\"](.+?)['\"]", source)
    assert found, "ChatPopup.jsx no longer defines WALK_QUESTION"
    assert found.group(1) == chat_module.WALK_QUESTION


def test_walk_question_is_an_opening_chip():
    """_get_suggestions() never runs on the first turn, so the chip must be seeded client-side.

    withWalkChip() is what guarantees it: a proactive message arriving with suggestions of its own
    used to replace the opening set wholesale, leaving the participant nothing to click.
    """
    source = (REPO / "frontend" / "src" / "components" / "ChatPopup.jsx").read_text()
    helper = re.search(r"function withWalkChip\(list\)\s*\{(.+?)\n\}", source, re.S)
    assert helper, "ChatPopup.jsx no longer defines withWalkChip()"
    assert "WALK_QUESTION" in helper.group(1)
    # Both places that set the chip list have to go through it, or the guarantee has a hole.
    assert re.search(r"useState\(withWalkChip\(initialMessage\?\.suggestions\)\)", source)
    assert re.search(r"setSuggestions\(withWalkChip\(initialMessage\.suggestions\)\)", source)


# --- The measurement reminder carried on the user's turn ----------------------------------

def test_walk_questions_carry_the_measurement_reminder():
    """agent.py's rule alone measured 0 of 6 fresh Runtime sessions; with this appended, 6 of 6."""
    augmented = chat_module._augment_walk_question(chat_module.WALK_QUESTION)
    assert augmented.startswith(chat_module.WALK_QUESTION)
    assert "do not ask me which school" in augmented
    assert "walk-times tool" in augmented


def test_the_measurement_reminder_never_claims_the_tool_exists():
    """Before Module 2 registers walkTimes there is no walk tool. "You have a tool that measures this"
    made the model invent minutes for five homes on the 2026-10-05 run (build 08603eaf), which erases
    the before half of Module 2's before/after."""
    augmented = chat_module._augment_walk_question(chat_module.WALK_QUESTION)
    assert "You have a tool" not in augmented
    assert "no minutes" in augmented


def test_the_measurement_reminder_caps_how_many_homes_are_measured():
    """"Every candidate" meant 22 sequential Gateway calls on the 2026-10-05 dry run: the turn ran past
    the API Lambda's 60-second timeout and the customer got no answer. Five is enough to rank."""
    augmented = chat_module._augment_walk_question(chat_module.WALK_QUESTION)
    assert "five best-matching" in augmented
    assert "every candidate" not in augmented


def test_reminder_is_not_stapled_to_unrelated_questions():
    for question in ("How much home can I afford?", "Am I ready to buy?", "Show me houses"):
        assert chat_module._augment_walk_question(question) == question, question


def test_reminder_is_not_stapled_to_a_commute_question():
    """A commute is the train or car journey the suburb scores cover, not a walk. On the dry run the
    appended rule made the Module 3 orchestrator answer "How long is the commute to Bristol?" with
    "I have no walk-times tool"."""
    for question in ("How long is the commute to Bristol from Keynsham?", "Is Saltford commutable?"):
        assert chat_module._augment_walk_question(question) == question, question


def test_reminder_tells_an_orchestrator_to_delegate():
    """After Module 3 the walk-times tool belongs to the Property specialist, not the orchestrator
    that reads this turn. "If you have none, say you cannot" was read literally."""
    augmented = chat_module._augment_walk_question(chat_module.WALK_QUESTION)
    assert "Property specialist" in augmented
    assert "only if nobody has one" in augmented


# --- The two-part instruction for "what can we afford, and which homes" ------------------------

MODULE_3_QUESTION = ("Now that you know about the school and the station, what can we actually afford"
                     " - and which homes should we actually look at?")


def test_homes_within_budget_question_carries_both_halves():
    """Dry run, Oct 2026: the orchestrator answered this with mortgage products and never named a
    home. The instruction now rides on the turn, as the walk rule does."""
    augmented = chat_module._augment_homes_question(MODULE_3_QUESTION)
    assert augmented.startswith(MODULE_3_QUESTION)
    assert "Answer both halves" in augmented
    assert "do not stop at mortgage products" in augmented
    assert "Property specialist if you have one" in augmented


def test_homes_hint_is_not_stapled_to_one_part_questions():
    for question in (
        "How much can I afford?",            # budget only: Finance's question
        "Show me houses in Keynsham",        # homes only: the orchestrator already routes this
        "I need to be within walking distance of a station",  # a requirement, Dream's turn
        chat_module.WALK_QUESTION,           # the walk rule owns walk questions
    ):
        assert chat_module._augment_homes_question(question) == question, question


def test_runtime_turn_never_carries_both_hints():
    """A walk question about affordable homes gets the walk rule, not the walk rule plus this one."""
    turn = chat_module._runtime_turn("Which affordable homes are within walking distance of the school?")
    assert "walk-times tool" in turn
    assert "Answer both halves" not in turn
    assert "valuation tool" not in turn


# --- The source-and-basis rule for valuation questions -----------------------------------------

VALUATION_QUESTION = "UK-001 is listed at £205,000. Is it fairly priced?"


def test_valuation_question_must_name_the_provider_and_basis():
    """Module 2's swap page compares Domuval's answer with Valtrove's. On the dry run the first
    answer gave a figure with no provider, so there was nothing to compare."""
    augmented = chat_module._augment_valuation_question(VALUATION_QUESTION)
    assert augmented.startswith(VALUATION_QUESTION)
    assert "provider name exactly as the tool returns it" in augmented
    assert "confidence level" in augmented
    assert "Do not answer from the listing price alone" in augmented


def test_valuation_hint_is_not_stapled_to_other_questions():
    for question in (
        "Show me houses in Keynsham",
        "How much can I afford?",
        MODULE_3_QUESTION,                   # the homes hint owns this one
        chat_module.WALK_QUESTION,
        "We value a garden more than a garage",   # a requirement, and "value" is not a trigger word
    ):
        assert chat_module._augment_valuation_question(question) == question, question


def test_reminder_is_not_stapled_to_a_walk_requirement():
    """Saving a requirement must not turn into an attempted property search."""
    question = (
        "Yes, we need to be within walking distance of Keynsham station, "
        "so we can stay a one-car family."
    )
    assert chat_module._augment_walk_question(question) == question


def test_reminder_leaves_existing_punctuation_alone():
    """The chip ends in no punctuation, but a typed question usually ends in '?'."""
    typed = chat_module._augment_walk_question("Anything I could walk to school from?")
    assert typed.startswith("Anything I could walk to school from? Each listing")
    chip = chat_module.WALK_QUESTION
    assert chat_module._augment_walk_question(chip).startswith(chip + ".")


def test_reminder_denies_the_disclaimer():
    """One recorded answer opened "I can't measure the exact walking times" - then measured five."""
    augmented = chat_module._augment_walk_question(chat_module.WALK_QUESTION)
    assert "do not tell me you cannot" in augmented


# --- What reaches the chat bubble, on both transports --------------------------------------

def test_the_briefs_header_never_reaches_the_customer():
    """_brief() must keep [customer:sarah] on the turn; the customer must never read it."""
    answer = "[customer:sarah] Keynsham is 12 minutes from the school."
    assert chat_module._presentable(answer) == "Keynsham is 12 minutes from the school."


def test_the_header_is_stripped_mid_answer_too():
    """A specialist summary the orchestrator quotes carries its own copy of the head."""
    answer = "Two areas fit. [customer:sarah] priorities=schools=0.8 Keynsham scores highest."
    cleaned = chat_module._presentable(answer)
    assert "[customer:" not in cleaned
    assert "Keynsham scores highest." in cleaned


def test_presentable_still_drops_the_scratchpad():
    """The new strip composes with the old ones rather than replacing them."""
    answer = "<thinking>[customer:sarah] check the tool</thinking>You could borrow 261,000."
    assert chat_module._presentable(answer) == "You could borrow 261,000."


def test_presentable_survives_an_empty_answer():
    """An answer that is nothing but a header becomes empty, and handle_chat's follow-up covers it."""
    assert chat_module._presentable("[customer:sarah]") == ""
    assert chat_module._presentable(None) == ""


def test_both_transports_sanitise_identically():
    """Two call sites, one function - so the HTTP and WebSocket bubbles cannot disagree."""
    source = (Path(chat_module.__file__).with_suffix(".py")).read_text()
    assert source.count("_presentable(agent_text)") == 2
    assert "_customer_facing_text(_strip_reasoning(agent_text))" not in source


# --- The mode dot, which Modules 2 and 3 tell the participant to read ---------------------

def _mode_colours() -> dict:
    source = (REPO / "frontend" / "src" / "components" / "ChatPopup.jsx").read_text()
    block = re.search(r"MODE_COLOUR\s*=\s*\{(.+?)\}", source, re.S)
    assert block, "ChatPopup.jsx no longer defines MODE_COLOUR"
    return dict(re.findall(r"(\w+):\s*'(#[0-9a-fA-F]{6})'", block.group(1)))


def test_every_mode_chat_can_report_has_a_colour():
    """chat.py's four mode values must all be nameable, or the dot falls back to the error red."""
    colours = _mode_colours()
    for mode in ("agentcore", "orchestrator", "inline", "error"):
        assert mode in colours, mode


def test_orchestrator_is_not_the_same_colour_as_error():
    """The content says 'green means Runtime, indigo means orchestrator'. A working answer
    sharing the error colour would read as a fault, and the before/after check would be unreadable."""
    colours = _mode_colours()
    assert colours["orchestrator"] != colours["error"]
    assert colours["agentcore"] != colours["orchestrator"]


def test_chat_reports_no_mode_the_frontend_cannot_colour():
    source = (REPO / "backend" / "api" / "chat.py").read_text()
    reported = set(re.findall(r'mode = "(\w+)"', source))
    assert reported, "no mode assignments found in chat.py"
    assert reported <= set(_mode_colours()), reported - set(_mode_colours())


def test_build_banker_serves_the_lambda_fallback_without_a_client():
    """The API Lambda has no Gateway client, so it gets the orchestrator and its specialists.

    D2's justification: a failed Runtime code deployment must degrade the demo, not break it. An agent
    built with tools=[None] would not degrade anything.
    """
    constructed = []

    class AgentSpy:
        def __init__(self, **kwargs):
            constructed.append(kwargs)

    with patch.object(banker_module, "Agent", AgentSpy):
        banker_module.build_banker(95)

    call = constructed[0]
    assert call["system_prompt"] is banker_module.BANKER_PROMPT
    assert None not in call["tools"]
    assert call["tools"], "the Lambda fallback must hold at least one specialist"


# --- The Lambda fallback must ask for the signed-in customer, not the session ------------


def test_try_orchestrator_passes_the_profile_id_not_the_session_id():
    """ask()'s second parameter is customer_id, not session_id - _brief() in personal_banker.py
    renders it into the prompt as [customer:...]. Before this fix, _try_orchestrator passed the
    session id in that slot, so the Lambda fallback asked Open Banking for a profile named after
    the session rather than the signed-in customer.
    """
    captured = {}

    def spy_ask(prompt, customer_id, readiness, context):
        captured["customer_id"] = customer_id
        return "answered by the lambda"

    state = {"profile": {"id": "emma"}, "readiness": {"score": 80}}
    with patch.object(chat_module, "ask_banker", spy_ask):
        chat_module._try_orchestrator("Show me houses", "sess-not-a-customer-id", state)

    assert captured["customer_id"] == "emma"
    assert captured["customer_id"] != "sess-not-a-customer-id"


def test_try_orchestrator_defaults_customer_id_when_profile_is_explicitly_none():
    """state.get("profile", {}) returns None, not {}, when the key exists and is explicitly
    null - .get("id") on None raises AttributeError, swallowed by the surrounding except, so the
    visible effect was the Lambda orchestrator skipped entirely and the answer silently degrading
    to the inline Converse path.
    """
    captured = {}

    def spy_ask(prompt, customer_id, readiness, context):
        captured["customer_id"] = customer_id
        return "answered by the lambda"

    state = {"profile": None, "readiness": {"score": 80}}
    with patch.object(chat_module, "ask_banker", spy_ask):
        result = chat_module._try_orchestrator("Show me houses", "sess", state)

    assert captured["customer_id"] == "sarah"
    assert result == "answered by the lambda"


# --- Fallback order: the Runtime is the taught path, the Lambda is the safety net --------


def test_runtime_is_tried_before_the_lambda_orchestrator():
    """Module 3's flow is Module 2's flow. If the Lambda answers first, the Runtime the
    participant just redeployed is never reached and the whole module is invisible.
    """
    calls = []

    def fake_runtime(prompt, session_id, profile, state=None, consent_news=None):
        calls.append("agentcore")
        return "answered by the Runtime"

    def fake_orchestrator(prompt, session_id, state):
        calls.append("orchestrator")
        return "answered by the lambda"

    with patch.object(chat_module, "_invoke_agentcore", fake_runtime):
        with patch.object(chat_module, "_try_orchestrator", fake_orchestrator):
            with patch.object(chat_module, "get_state", lambda s: {"profile": {"id": "sarah"}}):
                with patch.object(chat_module, "check_guardrail", lambda *a: None):
                    result = chat_module.handle_chat({"prompt": "Show me houses"}, "sess")

    assert calls == ["agentcore"]
    assert result["mode"] == "agentcore"
    assert result["result"] == "answered by the Runtime"


def test_lambda_orchestrator_answers_when_the_runtime_is_unavailable():
    """The inline orchestrator remains the safety net when the AgentCore Runtime is unavailable."""
    calls = []

    def dead_runtime(prompt, session_id, profile, state=None, consent_news=None):
        calls.append("agentcore")
        raise RuntimeError("RuntimeClientError: 500")

    def fake_orchestrator(prompt, session_id, state):
        calls.append("orchestrator")
        return "answered by the lambda"

    with patch.object(chat_module, "_invoke_agentcore", dead_runtime):
        with patch.object(chat_module, "_try_orchestrator", fake_orchestrator):
            with patch.object(chat_module, "get_state", lambda s: {"profile": {"id": "sarah"}}):
                with patch.object(chat_module, "check_guardrail", lambda *a: None):
                    result = chat_module.handle_chat({"prompt": "Show me houses"}, "sess")

    assert calls == ["agentcore", "orchestrator"]
    assert result["mode"] == "orchestrator"


def test_runtime_payload_carries_readiness_and_the_banker_context():
    """build_banker() needs readiness, and _brief() needs the same picture the Lambda built."""
    captured = {}

    class FakeBody:
        @staticmethod
        def read():
            return b'{"result": "ok"}'

    fake_client = MagicMock()
    fake_client.invoke_agent_runtime.side_effect = (
        lambda **kwargs: captured.update(kwargs) or {"response": FakeBody}
    )

    state = {
        "region": "uk",
        "readiness": {"score": 95},
        "affordability": {"max_property": 321700},
        "region_config": {"currency": "£"},
    }
    with patch.object(chat_module.boto3, "client", return_value=fake_client):
        chat_module._invoke_agentcore("Show me houses", "sess", {"id": "sarah"}, state)

    import json as _json

    payload = _json.loads(captured["payload"].decode())
    assert payload["readiness"] == 95
    assert payload["banker_context"]["budget_ceiling"] == 321700


# --- The conversation contract carried on every turn -------------------------------------

def test_every_runtime_turn_carries_the_conversation_contract():
    """Scope and coherence rules go on the turn, where Nova follows them, on every question."""
    for question in ("hi", "What's the weather in Bristol?", "How much can I afford?"):
        turn = chat_module._runtime_turn(question)
        assert turn.startswith(question), question
        assert turn.endswith(chat_module._TURN_CONTRACT), question


def test_the_contract_names_the_scope_and_the_decline():
    contract = chat_module._TURN_CONTRACT
    assert "buying and moving home" in contract
    assert "can't help with that" in contract
    assert "word for word" in contract
    # Both measured regressions of the first wording, pinned so they cannot come back.
    assert "Never take an action I have not agreed to" in contract
    assert "Only state facts a tool gave you" in contract
    assert "answer what i actually asked first" not in contract.lower()


def test_a_walk_question_carries_both_the_measurement_hint_and_the_contract():
    turn = chat_module._runtime_turn(chat_module.WALK_QUESTION)
    assert "do not ask me which school" in turn
    assert turn.index("walk-times tool") < turn.index(chat_module._TURN_CONTRACT)


def test_the_runtime_payload_carries_the_contract():
    captured = {}

    class FakeBody:
        @staticmethod
        def read():
            return b'{"result": "ok"}'

    fake_client = MagicMock()
    fake_client.invoke_agent_runtime.side_effect = (
        lambda **kwargs: captured.update(kwargs) or {"response": FakeBody}
    )
    with patch.object(chat_module.boto3, "client", return_value=fake_client):
        chat_module._invoke_agentcore("What's the weather?", "sess", {"id": "sarah"}, {"region": "uk"})

    import json as _json

    payload = _json.loads(captured["payload"].decode())
    assert payload["prompt"] == "What's the weather?" + chat_module._TURN_CONTRACT


def test_warmup_payload_carries_the_sessions_readiness():
    """The Runtime's warmup branch defaults readiness to 100 (band 2) when the payload omits
    it. Every persona below readiness 70 - Emma sits at 55 - would then rebuild on their first
    real message right after the warmup whose whole purpose is to avoid exactly that, unless
    warmup sends the session's own readiness instead of leaving it out.
    """
    captured = {}

    class FakeBody:
        @staticmethod
        def read():
            return b'{"result": "ok"}'

    fake_client = MagicMock()
    fake_client.invoke_agent_runtime.side_effect = (
        lambda **kwargs: captured.update(kwargs) or {"response": FakeBody}
    )

    with patch.object(chat_module.boto3, "client", return_value=fake_client):
        with patch.object(chat_module, "get_state", lambda s: {"region": "uk", "readiness": {"score": 55}}):
            chat_module.warmup_agentcore("sess")

    import json as _json

    payload = _json.loads(captured["payload"].decode())
    assert payload["type"] == "warmup"
    assert payload["readiness"] == 55


def test_warmup_payload_readiness_defaults_to_zero_not_100():
    """Same canonical expression as :207 and :405 - a session with no readiness score yet must
    warm band 0, not band 2. `or 100` would make the exploring band unreachable at warmup."""
    captured = {}

    class FakeBody:
        @staticmethod
        def read():
            return b'{"result": "ok"}'

    fake_client = MagicMock()
    fake_client.invoke_agent_runtime.side_effect = (
        lambda **kwargs: captured.update(kwargs) or {"response": FakeBody}
    )

    with patch.object(chat_module.boto3, "client", return_value=fake_client):
        with patch.object(chat_module, "get_state", lambda s: {"region": "uk"}):
            chat_module.warmup_agentcore("sess")

    import json as _json

    payload = _json.loads(captured["payload"].decode())
    assert payload["readiness"] == 0


def test_runtime_session_id_changes_when_the_container_is_redeployed():
    """AgentCore keeps one warm microVM per runtimeSessionId, and it serves the code version it started
    with for 15 idle minutes. session_id is build_session_id(sub, profile_id) - constant for a
    participant - so if the version is not in this string, `deploy.sh agentcore` is invisible until
    the microVM idles out, and every retry resets the clock. This asserts the id actually moves.
    """
    seen = []

    class FakeBody:
        @staticmethod
        def read():
            return b'{"result": "ok"}'

    fake_client = MagicMock()
    fake_client.invoke_agent_runtime.side_effect = (
        lambda **kwargs: seen.append(kwargs["runtimeSessionId"]) or {"response": FakeBody}
    )

    state = {"region": "uk"}
    for version in ("2", "3"):
        with patch.object(chat_module, "AGENT_VERSION", version):
            with patch.object(chat_module.boto3, "client", return_value=fake_client):
                chat_module._invoke_agentcore("Show me houses", "same-session", {"id": "sarah"}, state)

    assert seen[0] != seen[1], f"a redeploy must change the runtimeSessionId, got {seen[0]!r} twice"
    assert seen[0].startswith("v2-uk-same-session")
    assert seen[1].startswith("v3-uk-same-session")
    # AgentCore rejects anything shorter, which is why the production line pads.
    assert all(len(s) >= 33 for s in seen)


def test_only_one_place_builds_the_runtime_session_id():
    """Five call sites need the same string, and four of them once held their own copy of the formula.

    The copies went stale the moment AGENT_VERSION was introduced: warmup pre-warmed a microVM chat
    never used (and /warmup is how the Runtime rebuilds its agent), and both reset handlers stopped
    a session that did not exist - which they swallow as a warning, so Reset Demo reported success
    while clearing nothing. Everything must go through chat.build_runtime_session_id.
    """
    api = REPO / "backend" / "api"
    # vendor/ is 1,462 of the 1,492 .py files under api/ and is not ours to police: a botocore bump or
    # an --import re-vendor must not be able to fail this test, and a vendored file with a non-UTF-8
    # coding declaration would raise here rather than assert.
    builders = [
        f"{path.relative_to(api)}:{n}"
        for path in api.rglob("*.py")
        if "vendor" not in path.relative_to(api).parts
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if "ljust(33" in line
    ]
    assert len(builders) == 1, (
        f"the runtimeSessionId formula must exist once, in chat.build_runtime_session_id; found {builders}"
    )
    # ...and that one place must be the shared builder, not whichever caller happens to be last.
    source = (api / "chat.py").read_text()
    body = source.split("def build_runtime_session_id")[1].split("\ndef ")[0]
    assert "ljust(33" in body, f"the only builder is {builders[0]}, which is not build_runtime_session_id"


def test_all_five_call_sites_address_the_same_runtime_session():
    """The source check above is a proxy; this drives the five sites and compares what they send.

    It is the guarantee that matters, because three of the four non-chat sites fail *quietly*: warmup
    would pre-warm a microVM chat never reads (and the Runtime rebuilds its agent on that ping), and
    both reset handlers wrap stop_runtime_session in `except Exception: logger.warning`, so a Reset
    Demo that clears nothing still reports success. AGENT_VERSION is set to a value no copy of the old
    formula could produce, so a reintroduced `v2-` literal shows up as a mismatch rather than a pass.
    """
    from services import simulate as simulate_module
    from workflows import lifecycle as lifecycle_module

    seen = {}

    class FakeBody:
        @staticmethod
        def read():
            return b'{"result": "ok"}'

    def record(where):
        def capture(**kwargs):
            seen[where] = kwargs["runtimeSessionId"]
            return {"response": FakeBody}
        return capture

    state = {"region": "uk", "_session_id": "sub-123-sarah", "profile": {"id": "sarah"}}

    with patch.object(chat_module, "AGENT_VERSION", "7"):
        for where, drive in (
            ("invoke", lambda c: chat_module._invoke_agentcore("Show me houses", "sub-123-sarah", {"id": "sarah"}, state)),
            ("warmup", lambda c: chat_module.warmup_agentcore("sub-123-sarah")),
            ("simulate_reset", lambda c: simulate_module._stop_agent_session("sub-123-sarah", "uk")),
            ("event_reset", lambda c: lifecycle_module.event_reset(dict(state))),
            ("event_reset_profile", lambda c: lifecycle_module.event_reset_profile(dict(state))),
        ):
            client = MagicMock()
            client.invoke_agent_runtime.side_effect = record(where)
            client.stop_runtime_session.side_effect = record(where)
            with patch("boto3.client", return_value=client):
                with patch.object(chat_module, "get_state", lambda s: {"region": "uk"}):
                    with patch.object(lifecycle_module, "clear_memories", lambda s: None):
                        with patch.object(simulate_module, "logger", MagicMock()):
                            drive(client)

    assert len(seen) == 5, f"a call site never reached AgentCore: {sorted(seen)}"
    assert len(set(seen.values())) == 1, f"the five sites disagree: {seen}"
    only = next(iter(seen.values()))
    assert only.startswith("v7-uk-sub-123-sarah"), only
    assert len(only) >= 33


def test_agent_version_is_wired_from_cdk_runtime_to_lambda():
    """CDK must pass each direct-code Runtime version to chat.py as AGENT_VERSION."""
    deploy = (REPO / "scripts" / "deploy.sh").read_text()
    ai = (REPO / "cdk" / "lib" / "ai.ts").read_text()
    app_stack = (REPO / "cdk" / "lib" / "app-stack.ts").read_text()
    compute = (REPO / "cdk" / "lib" / "compute.ts").read_text()
    chat_source = (REPO / "backend" / "api" / "chat.py").read_text()

    assert 'runtime.agentRuntimeVersion' in ai
    assert 'this.runtimeVersion = runtime.agentRuntimeVersion' in ai
    assert 'agentCore.runtimeVersion' in app_stack
    assert "addEnvironment('AGENT_VERSION', runtimeVersion)" in compute
    assert 'os.environ.get("AGENT_VERSION"' in chat_source
    assert '"$SCRIPT_DIR/cdk-deploy.sh" app' in deploy


def test_both_transports_agree_on_which_agent_answers():
    """The WebSocket is the primary transport, so an inverted HTTP chain alone changes nothing
    a participant can see. Driving handle_chat_ws behaviourally is possible - see
    test_ws_orchestrator_answer_is_sent below, which patches chat_module.boto3.client the same
    way test_runtime_payload_carries_readiness_and_the_banker_context does - but this test
    guards the code's shape directly, independent of which branch any one scenario happens to
    take.
    """
    import inspect

    for handler in (chat_module.handle_chat, chat_module.handle_chat_ws):
        source = inspect.getsource(handler)
        runtime_at = source.index("_invoke_agentcore")
        orchestrator_at = source.index("_try_orchestrator")
        inline_at = source.index("_invoke_inline")
        assert runtime_at < orchestrator_at < inline_at, handler.__name__


def _ws_done_frame(apigw) -> dict:
    """The one frame handle_chat_ws sends with the final answer, out of whatever it sent."""
    import json as _json

    frames = [_json.loads(call.kwargs["Data"].decode()) for call in apigw.post_to_connection.call_args_list]
    return next(f for f in frames if f["type"] == "done")


def test_ws_orchestrator_answer_is_sent():
    """The primary transport's 'orchestrator answered' branch had no behavioural cover before -
    only the source-order test above touches it. Driving handle_chat_ws needs nothing more than
    patching chat_module.boto3.client, the same trick test_runtime_payload_carries_readiness_and_
    the_banker_context uses; send() swallows its own errors, so no live API Gateway connection
    is required. ORCHESTRATOR_ENABLED stays at its real default (true) and only ask_banker - the
    dependency _try_orchestrator calls - is faked, so the real _try_orchestrator runs.
    """
    apigw = MagicMock()

    def dead_runtime(prompt, session_id, profile, state=None, consent_news=None):
        raise RuntimeError("RuntimeClientError: 500")

    with patch.object(chat_module.boto3, "client", return_value=apigw):
        with patch.object(chat_module, "_invoke_agentcore", dead_runtime):
            with patch.object(chat_module, "ask_banker", return_value="answered by the lambda orchestrator"):
                with patch.object(chat_module, "get_state", lambda s: {"profile": {"id": "sarah"}}):
                    with patch.object(chat_module, "check_guardrail", lambda *a: None):
                        chat_module.handle_chat_ws(
                            {"prompt": "Show me houses"},
                            "sess",
                            "conn-1",
                            "https://example.execute-api.us-east-1.amazonaws.com/prod",
                        )

    done = _ws_done_frame(apigw)
    assert done["mode"] == "orchestrator"
    assert done["text"] == "answered by the lambda orchestrator"


# --- An empty (non-raising) Runtime answer is a failure too, not a final answer -----------


def test_empty_runtime_answer_falls_through_to_the_lambda_orchestrator():
    """Agent sometimes returns empty after a tool call - chat.py's own comment on the
    contextual-follow-up block says this happens in practice. Neither _invoke_agentcore path
    raises here, so before this fix nothing would have reached the orchestrator.
    """
    calls = []

    def empty_runtime(prompt, session_id, profile, state=None, consent_news=None):
        calls.append("agentcore")
        return "   "

    def fake_orchestrator(prompt, session_id, state):
        calls.append("orchestrator")
        return "answered by the lambda"

    with patch.object(chat_module, "_invoke_agentcore", empty_runtime):
        with patch.object(chat_module, "_try_orchestrator", fake_orchestrator):
            with patch.object(chat_module, "get_state", lambda s: {"profile": {"id": "sarah"}}):
                with patch.object(chat_module, "check_guardrail", lambda *a: None):
                    result = chat_module.handle_chat({"prompt": "Show me houses"}, "sess")

    assert calls == ["agentcore", "orchestrator"]
    assert result["mode"] == "orchestrator"
    assert result["result"] == "answered by the lambda"


def test_ws_empty_runtime_answer_falls_through_to_the_lambda_orchestrator():
    """Same failure mode, same fix, on the transport participants actually use."""
    apigw = MagicMock()

    def empty_runtime(prompt, session_id, profile, state=None, consent_news=None):
        return ""

    def fake_orchestrator(prompt, session_id, state):
        return "answered by the lambda"

    with patch.object(chat_module.boto3, "client", return_value=apigw):
        with patch.object(chat_module, "_invoke_agentcore", empty_runtime):
            with patch.object(chat_module, "_try_orchestrator", fake_orchestrator):
                with patch.object(chat_module, "get_state", lambda s: {"profile": {"id": "sarah"}}):
                    with patch.object(chat_module, "check_guardrail", lambda *a: None):
                        chat_module.handle_chat_ws(
                            {"prompt": "Show me houses"},
                            "sess",
                            "conn-1",
                            "https://example.execute-api.us-east-1.amazonaws.com/prod",
                        )

    done = _ws_done_frame(apigw)
    assert done["mode"] == "orchestrator"
    assert done["text"] == "answered by the lambda"


def test_ws_guardrail_decline_is_an_answer_not_an_error():
    """A declined advice question is the guardrail working. Sent as type "error" it turned the chat
    header red on Module 5's own success case (2026-10-05 local run)."""
    apigw = MagicMock()
    with patch.object(chat_module.boto3, "client", return_value=apigw):
        with patch.object(chat_module, "check_guardrail", lambda *a: "I cannot provide regulated advice."):
            chat_module.handle_chat_ws(
                {"prompt": "Should I sell my investments?"}, "sess", "conn-1",
                "https://example.execute-api.us-east-1.amazonaws.com/prod",
            )
    done = _ws_done_frame(apigw)
    assert done["text"] == "I cannot provide regulated advice."
    assert done["mode"] == "guardrail"
