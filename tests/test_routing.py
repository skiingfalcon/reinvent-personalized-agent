"""Specification tests for readiness-gated specialist routing.

These tests inspect the orchestrator's deterministic gate and construction
only. They never invoke the banker or a specialist, so no model or deployed
AWS environment is required.
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent / "backend" / "api"))

# config.py creates its DynamoDB resource at import time.
mock_ddb_resource = MagicMock()
mock_ddb_resource.Table.return_value = MagicMock()
test_environment = {
    "AWS_REGION": "us-east-1",
    "STATE_TABLE": "test-sessions",
}

with patch.dict(os.environ, test_environment):
    with patch("boto3.resource", return_value=mock_ddb_resource):
        import agents.personal_banker as banker_module
        import agents.dream_agent as dream_module
        from agents.discover_agent import discover_agent
        from agents.dream_agent import dream_agent
        from agents.finance_agent import finance_agent
        from agents.pfm_agent import pfm_agent
        from agents.property_agent import property_agent


def _assert_same_tools(actual, expected):
    """Compare decorated specialist callables by identity and order."""
    assert len(actual) == len(expected)
    assert all(left is right for left, right in zip(actual, expected))


def _contains_identity(tools, expected):
    """Check for a decorated specialist callable by identity."""
    return any(candidate is expected for candidate in tools)


def test_route_exploring():
    """Exploring customers receive only Dream and PFM support."""
    _assert_same_tools(
        banker_module.route("", banker_module.READINESS_EXPLORING - 1),
        [dream_agent, pfm_agent],
    )


def test_route_qualifying():
    """Qualifying customers retain Dream while gaining PFM and Finance support."""
    _assert_same_tools(
        banker_module.route("", banker_module.READINESS_EXPLORING),
        [dream_agent, pfm_agent, finance_agent],
    )


def test_dream_specialist_can_persist_stated_requirements():
    """Preference statements still have an owner after the monolith is removed."""
    assert dream_module._remember_requirements in dream_module.DREAM_TOOLS
    collected = {}
    remember = dream_module._remember_requirements(collected)
    constraint = {
        "id": "garden-household",
        "type": "lifestyle",
        "subtype": "garden",
        "for": "household",
        "label": "Proper garden for Labrador",
        "value": {"kind": "proper garden"},
        "priority": "must",
        "source": "conversation",
    }

    with patch.object(
        dream_module,
        "invoke_tool",
        return_value={"status": "updated"},
    ) as invoke:
        result = json.loads(remember([constraint]))

    assert result == {"status": "updated"}
    assert collected["stated_constraints"] == [constraint]
    invoke.assert_called_once_with("update_session", {"constraints": [constraint]})


def test_dream_normalizes_the_noise_card_label():
    """Quiet-street wording should render as the stable Module 1 `noise` attribute."""
    collected = {}
    remember = dream_module._remember_requirements(collected)
    constraint = {
        "id": "quiet-street",
        "type": "lifestyle",
        "subtype": "noise",
        "for": "household",
        "label": "street",
        "value": "quiet",
        "priority": "must",
        "quote": "a quiet street matters",
        "source": "conversation",
    }

    with patch.object(
        dream_module,
        "invoke_tool",
        return_value={"status": "updated"},
    ) as invoke:
        remember([constraint])

    expected = {
        **constraint,
        "id": "noise-household",
        "label": "noise",
    }
    assert collected["stated_constraints"] == [expected]
    invoke.assert_called_once_with("update_session", {"constraints": [expected]})


def test_dream_prompt_forbids_invented_place_names_and_duplicate_school_requirements():
    """The first scenario turn cannot guess the school named only in the next turn."""
    assert "Never invent or infer a named place" in dream_module.DREAM_PROMPT
    assert 'id="school-daughter"' in dream_module.DREAM_PROMPT
    assert "update that same id" in dream_module.DREAM_PROMPT


def test_stated_requirement_routes_only_to_dream():
    """A preference statement is saved before broader journey work can begin."""
    for question in (
        "I need a proper garden for my Labrador.",
        "We would like to be close to a gym.",
        "A quiet street matters too.",
    ):
        _assert_same_tools(
            banker_module.route(question, banker_module.READINESS_QUALIFIED),
            [dream_agent],
        )


def test_stated_requirement_is_dispatched_directly_to_dream():
    """The outer model cannot skip Dream when the turn must persist customer data."""
    with patch.object(
        banker_module,
        "dream_agent",
        return_value={"summary": "Got it — a quiet street matters."},
    ) as dream:
        result = banker_module.answer_stated_requirement(
            "A quiet street matters too.",
            "sarah",
        )

    assert result == "Got it — a quiet street matters."
    dream.assert_called_once_with(
        question="A quiet street matters too.",
        customer_id="sarah",
    )


def test_stated_requirement_receives_prior_context_for_pronouns():
    """A follow-up such as 'her school' can resolve the daughter from the prior turn."""
    context = {
        "constraints": [{
            "for": "daughter",
            "label": "secondary school",
            "value": "within walking distance",
            "quote": "my daughter starts secondary school in September",
        }]
    }
    with patch.object(
        banker_module,
        "dream_agent",
        return_value={"summary": "Saved Wellsway School."},
    ) as dream:
        banker_module.answer_stated_requirement(
            "Her new school is Wellsway School.",
            "sarah",
            context,
        )

    question = dream.call_args.kwargs["question"]
    assert '"for": "daughter"' in question
    assert question.endswith("Her new school is Wellsway School.")


def test_exact_workshop_requirement_phrasing_is_detected():
    """The participant script must take the persistence path verbatim."""
    for question in (
        "I'm looking to move - my daughter starts secondary school in September "
        "and I want us to live within walking distance of it.",
        "Yes, we need to be within walking distance of Keynsham station, "
        "so we can stay a one-car family.",
        "Her new school is Wellsway School - we got the place last week.",
    ):
        assert banker_module.is_stated_requirement(question)


def test_route_qualified_includes_property():
    """Qualified customers retain Dream and can reach Finance, Discover, and Property."""
    tools = banker_module.route("", banker_module.READINESS_QUALIFIED)

    assert _contains_identity(tools, dream_agent)
    assert _contains_identity(tools, finance_agent)
    assert _contains_identity(tools, discover_agent)
    assert _contains_identity(tools, property_agent)


def test_route_property_gated_below_qualified():
    """Property remains unavailable in every readiness band below qualified."""
    for readiness in (
        0,
        banker_module.READINESS_EXPLORING - 1,
        banker_module.READINESS_EXPLORING,
        banker_module.READINESS_QUALIFIED - 1,
    ):
        assert not _contains_identity(
            banker_module.route("", readiness),
            property_agent,
        )


def test_route_band_boundaries():
    """The exact thresholds enter their documented readiness bands."""
    _assert_same_tools(
        banker_module.route("", banker_module.READINESS_EXPLORING - 1),
        [dream_agent, pfm_agent],
    )
    _assert_same_tools(
        banker_module.route("", banker_module.READINESS_EXPLORING),
        [dream_agent, pfm_agent, finance_agent],
    )
    _assert_same_tools(
        banker_module.route("", banker_module.READINESS_QUALIFIED - 1),
        [dream_agent, pfm_agent, finance_agent],
    )

    qualified = banker_module.route("", banker_module.READINESS_QUALIFIED)
    assert _contains_identity(qualified, dream_agent)
    assert _contains_identity(qualified, finance_agent)
    assert _contains_identity(qualified, discover_agent)
    assert _contains_identity(qualified, property_agent)


def test_property_agent_registered():
    """The complete specialist registry includes Property exactly once."""
    assert len(banker_module.SPECIALISTS) == 5
    matches = (tool is property_agent for tool in banker_module.SPECIALISTS)
    property_count = sum(matches)
    assert property_count == 1


def test_banker_prompt_mentions_property():
    """The live prompt describes Property without exercise scaffolding."""
    prompt = banker_module.BANKER_PROMPT
    lowered = prompt.lower()

    assert "property_agent" in prompt
    assert "todo" not in lowered
    assert "not yet registered" not in lowered


def test_build_banker_wires_route_output():
    """Banker construction uses the readiness gate for its toolset."""
    constructed = []

    class AgentSpy:
        def __init__(self, **kwargs):
            constructed.append(kwargs)

    with patch.object(banker_module, "Agent", AgentSpy):
        for readiness in (20, 88):
            banker_module.build_banker(readiness)

    for call, readiness in zip(constructed, (20, 88)):
        _assert_same_tools(call["tools"], banker_module.route("", readiness))


def test_brief_carries_the_budget_ceiling():
    """The orchestrator is told the ceiling rather than left to invent one."""
    text = banker_module._brief(
        "Find me a good property.",
        "sarah",
        {"currency": "£", "budget_ceiling": 321700},
    )

    assert "321700" in text
    assert "£321700" in text
    assert "budget ceiling" in text


def test_brief_carries_the_neighborhood_shortlist():
    """Property is the only specialist that needs upstream areas as arguments."""
    text = banker_module._brief(
        "Find me a good property.",
        "sarah",
        {"neighborhoods": ["Horfield", "Whitchurch", "Keynsham"]},
    )

    assert "Horfield" in text
    assert "Whitchurch" in text
    assert "Keynsham" in text


def test_brief_renders_priorities_and_constraints():
    """Priorities and constraint labels both reach the turn, in a fixed shape."""
    text = banker_module._brief(
        "Find me a good property.",
        "sarah",
        {
            "priorities": {"schools": 90, "nature": 70},
            "constraints": [{"label": "walk to Cotham School under 15 mins"}, {"label": "garden"}],
        },
    )

    assert "priorities: schools=90, nature=70" in text
    assert "constraints: walk to Cotham School under 15 mins; garden" in text


def test_brief_without_context_is_unchanged():
    """An unpopulated session must degrade to the pre-change string, not raise.

    Both None and an empty dict, and also a context carrying only a currency - which is what
    _banker_context returns for a session with no affordability, no life profile and no scored
    suburbs, because it always sets the currency.
    """
    expected = "[customer:sarah] Find me a good property."

    for context in (None, {}, {"currency": "£"}):
        assert banker_module._brief("Find me a good property.", "sarah", context) == expected


def test_brief_puts_the_question_last():
    """Facts first, question last - the model answers the question it ends on."""
    text = banker_module._brief("Find me a good property.", "sarah", {"budget_ceiling": 321700})

    assert text.splitlines()[0] == "[customer:sarah]"
    assert text.splitlines()[-1] == "Find me a good property."


def test_ask_accepts_context_without_requiring_it():
    """ask() gains a fourth parameter that is optional, so every existing caller still works."""
    import inspect

    signature = inspect.signature(banker_module.ask)

    assert "context" in signature.parameters
    assert signature.parameters["context"].default is None


def test_build_banker_takes_the_monolith_client_before_the_exercise():
    """Module 2's agent is this same file, handed the whole Gateway client.

    The Runtime calls build_banker(readiness, mcp_client, SYSTEM_PROMPT) in both
    trees, so the signature must accept all three however the body is written.
    """
    import inspect

    parameters = inspect.signature(banker_module.build_banker).parameters

    assert list(parameters) == ["readiness", "mcp_client", "monolith_prompt"]
    assert parameters["mcp_client"].default is None
    assert parameters["monolith_prompt"].default == ""


def test_build_banker_ignores_the_monolith_client_after_the_exercise():
    """Module 3.4 replaces tools=[mcp_client] with route(readiness). Passing a client must
    not put it back: a specialist toolset and the whole Gateway are the two states, never both.
    """
    constructed = []

    class AgentSpy:
        def __init__(self, **kwargs):
            constructed.append(kwargs)

    sentinel_client = object()
    with patch.object(banker_module, "Agent", AgentSpy):
        banker_module.build_banker(88, sentinel_client, "a monolith prompt")

    call = constructed[0]
    assert sentinel_client not in call["tools"]
    assert call["system_prompt"] is banker_module.BANKER_PROMPT
    _assert_same_tools(call["tools"], banker_module.route("", 88))


def test_the_deferral_mechanism_is_gone():
    """The orchestrator no longer answers with nothing.

    chat.py tries the Runtime first now, so there is nothing to defer to and no sentinel for
    the model to paraphrase. Anything still importing these names is stale.
    """
    for name in ("defers_to_gateway", "needs_property_specialist", "NEEDS_PROPERTY_SPECIALIST",
                 "detect_tradeoff"):
        assert not hasattr(banker_module, name), name


def test_banker_prompt_no_longer_offers_a_sentinel():
    """A rule telling the model to answer with one bare word has no reader left."""
    assert "NEEDS_PROPERTY_SPECIALIST" not in banker_module.BANKER_PROMPT


# --- The banker leads Module 1's interview ------------------------------------------------------
# The script used to have the participant volunteer a school name, a station and a garden although
# nothing had asked. Each acknowledgement is now built in code from what Dream saved: it confirms in
# the second person, then asks for the next thing still missing.

_SCHOOL_UNNAMED = {"id": "school-daughter", "subtype": "school_proximity", "for": "daughter", "label": "school"}
_SCHOOL_NAMED = {"id": "school-daughter", "subtype": "school_proximity", "for": "daughter", "label": "Wellsway School"}
_STATION = {"id": "station-household", "subtype": "station_proximity", "for": "household", "label": "Keynsham station"}
_GARDEN = {"id": "garden-household", "subtype": "garden", "for": "household", "label": "garden",
           "quote": "We've got a Labrador, so we need a proper garden"}
_NOISE = {"id": "noise-household", "subtype": "noise", "for": "household", "label": "noise"}


def _reply(saved, prior=()):
    result = {"summary": "The requirement for her daughter's school has been noted.", "stated_constraints": list(saved)}
    with patch.object(banker_module, "dream_agent", return_value=result):
        return banker_module.answer_stated_requirement("...", "sarah", {"constraints": list(prior)})


def test_an_unnamed_school_is_confirmed_then_asked_for():
    assert _reply([_SCHOOL_UNNAMED]) == (
        "Got it: a home within walking distance of your daughter's new school. "
        "Which school will she be going to?"
    )


def test_a_named_school_names_its_area_then_asks_about_transport():
    assert _reply([_SCHOOL_NAMED], [_SCHOOL_UNNAMED]) == (
        "Wellsway School, noted. It's in Keynsham, with Saltford and Whitchurch close by. "
        "How does the family get around? Do you need to be near a station?"
    )


def test_a_station_is_confirmed_then_the_home_itself_is_asked_about():
    assert _reply([_STATION], [_SCHOOL_NAMED]) == (
        "Keynsham station, noted. Anything about the home itself, like a garden, parking or a quiet street?"
    )


def test_the_last_requirements_close_the_interview():
    assert _reply([_GARDEN, _NOISE], [_SCHOOL_NAMED, _STATION]) == (
        "A proper garden for your Labrador and a quiet street, noted. "
        "That's what I need to start. Want me to show you areas that fit?"
    )


def test_nothing_saved_keeps_dreams_own_sentence():
    assert _reply([]) == "The requirement for her daughter's school has been noted."


# --- Questions about the customer's own figures go straight to Finance --------------------------
# The orchestrator sent "What income and savings figures is my ceiling based on?" to Dream about one
# time in three (2026-10-05), and a refusal in the history made every later ask repeat it.

def test_figures_questions_are_recognised():
    for question in (
        "What income and savings figures is my £321,700 ceiling based on?",
        "How much deposit do I have?",
        "What is my borrowing ceiling?",
    ):
        assert banker_module.is_figures_question(question), question
    for question in (
        "Now that you know about the school and Jenny's commute, what can we actually afford - "
        "and which homes should we actually look at?",
        "Find houses within walking distance of the school",
        "Yes, we need to be within walking distance of Keynsham station, so we can stay a one-car family.",
    ):
        assert not banker_module.is_figures_question(question), question


def test_figures_questions_are_answered_by_finance():
    with patch.object(banker_module, "finance_agent", return_value={"summary": "Income £58,000; savings £60,700."}) as finance:
        reply = banker_module.answer_figures_question("What is my borrowing ceiling?", "sarah")
    assert reply == "Income £58,000; savings £60,700."
    assert finance.call_args.kwargs["customer_id"] == "sarah"


def test_figures_shortcut_respects_the_readiness_gate():
    """Below the band where route() offers Finance, the shortcut must not hand it over either."""
    low = min(range(0, 101), key=lambda r: (banker_module.finance_agent in banker_module.route("", r), r))
    if banker_module.finance_agent in banker_module.route("", low):
        return  # Finance is offered at every readiness in this tree
    assert not banker_module.figures_shortcut_allowed(low)
    assert banker_module.figures_shortcut_allowed(95)
