"""Specification tests for the Module 4 preference-memory integration.

The tests use mocked AgentCore clients. They validate the participant's wiring
without creating AWS events, invoking a model, or reading deployed customer data.
"""

import inspect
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

with patch.dict(
    os.environ,
    {
        "AWS_REGION": "us-east-1",
        "STATE_TABLE": "test-sessions",
        "AGENTCORE_MEMORY_ID": "test-memory",
    },
):
    with patch("boto3.resource", return_value=mock_ddb_resource):
        import config
        import memory
        import chat
        import agents.personal_banker as banker


def test_strategy_id_is_resolved_by_name_and_cached():
    """The generated strategy ID is discovered once, never hard-coded."""
    assert hasattr(memory, "_get_preference_strategy_id"), (
        "Implement _get_preference_strategy_id() at the Module 4.2 TODO in memory.py"
    )

    resolve = memory._get_preference_strategy_id
    assert hasattr(resolve, "cache_clear"), (
        "Decorate _get_preference_strategy_id() with @lru_cache(maxsize=1)"
    )

    control = MagicMock()
    control.get_memory.return_value = {
        "memory": {
            "strategies": [
                {"name": "anotherStrategy", "strategyId": "other-123"},
                {"name": "homePreferences", "strategyId": "prefs-456"},
            ]
        }
    }

    resolve.cache_clear()
    try:
        with patch.object(memory, "_get_control_client", return_value=control):
            assert resolve() == "prefs-456"
            assert resolve() == "prefs-456"
    finally:
        resolve.cache_clear()

    control.get_memory.assert_called_once_with(
        memoryId=memory.MEMORY_ID,
        view="full",
    )


def test_write_profile_fact_creates_one_customer_event():
    """A selected statement becomes one conversational AgentCore event."""
    assert len(inspect.signature(memory.write_profile_fact).parameters) == 3, (
        "Update write_profile_fact() to accept actor_id, session_id, and fact"
    )

    client = MagicMock()
    fact = {
        "text": "I need a proper garden for my Labrador.",
        "source": "customer_stated",
        "purpose": "home_personalization",
    }

    with patch.object(memory, "_get_client", return_value=client):
        memory.write_profile_fact("shared-workshop-user", "session-123", fact)

    client.create_event.assert_called_once()
    request = client.create_event.call_args.kwargs

    assert request["memoryId"] == memory.MEMORY_ID
    assert request["actorId"] == "shared-workshop-user"
    assert request["sessionId"] == "session-123"
    assert request["payload"] == [
        {
            "conversational": {
                "role": "USER",
                "content": {"text": fact["text"]},
            }
        }
    ]
    assert request["metadata"]["source"]["stringValue"] == "customer_stated"
    assert (
        request["metadata"]["purpose"]["stringValue"]
        == "home_personalization"
    )
    assert request["clientToken"]
    assert request["eventTimestamp"].tzinfo is not None


def test_read_profile_uses_strategy_and_actor_namespace():
    """Retrieval is limited to homePreferences and the requested actor."""
    assert hasattr(memory, "_get_preference_strategy_id"), (
        "Implement _get_preference_strategy_id() before read_profile()"
    )
    assert len(inspect.signature(memory.read_profile).parameters) == 3, (
        "Update read_profile() to accept actor_id, query, and max_results"
    )

    client = MagicMock()
    client.retrieve_memory_records.return_value = {
        "memoryRecordSummaries": [
            {
                "content": {
                    "text": json.dumps({
                        "context": "Choosing a home",
                        "preference": "Prefers a proper garden",
                        "categories": ["garden"],
                    })
                }
            },
            {"content": {"text": "Prefers a quiet street"}},
        ]
    }

    with (
        patch.object(
            memory,
            "_get_preference_strategy_id",
            return_value="prefs-456",
        ),
        patch.object(memory, "_get_client", return_value=client),
    ):
        result = memory.read_profile("actor-789", "Which homes fit?", 2)

    assert result == [
        "Prefers a proper garden",
        "Prefers a quiet street",
    ]

    client.retrieve_memory_records.assert_called_once_with(
        memoryId=memory.MEMORY_ID,
        namespace="/strategies/prefs-456/actors/actor-789/preferences",
        searchCriteria={
            "searchQuery": "Which homes fit?",
            "memoryStrategyId": "prefs-456",
            "topK": 2,
        },
        maxResults=2,
    )

    with patch.object(
        memory,
        "_get_preference_strategy_id",
        side_effect=RuntimeError("strategy is not active"),
    ):
        assert memory.read_profile("actor-789", "Which homes fit?", 2) == [], (
            "If the strategy cannot be resolved, read_profile() must return [] "
            "instead of breaking the chat"
        )


def test_both_chat_transports_read_and_write_preferences():
    """HTTP and WebSocket chat must use the same preference-memory path."""
    source = inspect.getsource(chat)

    assert source.count("read_profile(") >= 2, (
        "Call read_profile() in both handle_chat() and handle_chat_ws()"
    )
    assert source.count("write_profile_fact(") >= 2, (
        "Call write_profile_fact() in both handle_chat() and handle_chat_ws()"
    )
    assert source.count("_preference_revision(state) > preference_revision_before") >= 2, (
        "Write memory only after the agent deliberately persisted a preference update"
    )


def test_preference_revision_is_an_agent_owned_signal():
    """Only update_session advances the signal consumed by the chat handlers."""
    assert chat._preference_revision({}) == 0
    assert chat._preference_revision({"_preference_revision": 3}) == 3
    assert chat._preference_revision({"_preference_revision": "4"}) == 4
    assert chat._preference_revision({"_preference_revision": "bad"}) == 0


def test_update_session_advances_revision_before_rescoring():
    """The MCP tool persists the agent decision before the API reads state to re-score it."""
    state_store = {
        "constraints": [],
        "suburbs": [{"name": "Bath"}],
        "life_profile": {
            "attributes": [{"label": "Dog owner", "source": "transaction"}],
            "priorities": {},
        },
    }

    class SessionTable:
        def get_item(self, **_kwargs):
            return {"Item": {"state": json.dumps(state_store)}}

        def put_item(self, Item):
            state_store.clear()
            state_store.update(json.loads(Item["state"]))

    ddb = MagicMock()
    ddb.Table.return_value = SessionTable()
    spec = importlib.util.spec_from_file_location(
        "mcp_index_for_preference_test",
        REPO / "backend" / "mcp_server" / "index.py",
    )
    mcp_index = importlib.util.module_from_spec(spec)
    with patch("boto3.resource", return_value=ddb):
        spec.loader.exec_module(mcp_index)

    observed_before_rescore = {}

    def rescore(_event_name, _session_id):
        observed_before_rescore.update(state_store)
        return state_store

    constraint = {
        "id": "gym-household",
        "type": "spatial",
        "subtype": "place_proximity",
        "for": "household",
        "label": "Close to a gym",
        "value": {"place_type": "gym"},
        "priority": "important",
        "quote": "I would like to be close to a gym.",
        "source": "conversation",
    }

    with patch.object(mcp_index, "_invoke_event", side_effect=rescore):
        result = mcp_index.tool_update_session(
            {
                "session_id": "session-123",
                "constraints": [constraint],
            }
        )

    assert result["status"] == "updated"
    assert observed_before_rescore["_preference_revision"] == 1
    assert observed_before_rescore["constraints"] == [constraint]
    assert state_store["_preference_revision"] == 1

    # Repeating the same explicit preference still records a new agent decision. This lets a
    # workshop environment seed long-term memory even when its DynamoDB constraint predates
    # the Module 4 deployment.
    with patch.object(mcp_index, "_invoke_event", return_value=state_store):
        mcp_index.tool_update_session(
            {
                "session_id": "session-123",
                "constraints": [constraint],
            }
        )
    assert state_store["_preference_revision"] == 2


def test_banker_context_and_brief_include_remembered_preferences():
    """The Runtime and fallback receive the same remembered requirements."""
    remembered = [
        "Prefers a proper garden",
        "Prefers a quiet street",
    ]
    context = chat._banker_context(
        {
            "region_config": {"currency": "£"},
            "_remembered_preferences": remembered,
        }
    )

    assert context["remembered_preferences"] == remembered

    brief = banker._brief(
        "Show me suitable homes.",
        "sarah",
        context,
    )
    assert "remembered preferences" in brief.lower()
    assert "proper garden" in brief
    assert "quiet street" in brief


def test_remembered_preferences_are_not_persisted_to_dynamodb():
    """AgentCore remains the source of truth for retrieved preferences."""
    table = MagicMock()
    state = {
        "profile": {"id": "sarah"},
        "_remembered_preferences": ["Prefers a proper garden"],
    }

    with patch.object(config, "table", table):
        config.save_state(state, "session-123")

    table.put_item.assert_called_once()
    saved = json.loads(table.put_item.call_args.kwargs["Item"]["state"])
    assert "_remembered_preferences" not in saved


def test_memory_recall_uses_durable_preferences_without_the_model():
    """A neutral recall question reports only actor-scoped AgentCore records."""
    question = "What home requirements do you remember for me?"
    context = {
        "remembered_preferences": [
            json.dumps({
                "context": "Choosing a home",
                "preference": "Needs a proper garden for a Labrador",
            }),
            "Prefers a quiet street",
        ],
        "constraints": [{"label": "Garden would be nice"}],
    }

    assert banker.is_memory_recall(question)
    answer = banker.answer_memory_recall(context)
    assert "Needs a proper garden for a Labrador" in answer
    assert "Prefers a quiet street" in answer
    assert "Garden would be nice" not in answer

    with patch.object(banker, "build_banker") as build:
        assert banker.ask(question, "sarah", 95, context) == answer
    build.assert_not_called()


def test_recommendation_question_is_not_mistaken_for_memory_recall():
    """Remembered preferences still reach specialists for an actionable request."""
    assert not banker.is_memory_recall(
        "What homes do you recommend for me based on what you remember?"
    )
