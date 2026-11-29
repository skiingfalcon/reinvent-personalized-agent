"""Specification tests for the Module 4 customer-memory boundary.

These tests are deliberately separate from test_profile_isolation.py. That
file protects the profile ID sent to Gateway tools; this file protects the
actor ID used for AgentCore long-term memory.

Nothing here calls AWS or invokes a model.
"""

import ast
import inspect
import os
import sys
import textwrap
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
        import memory
        import chat


def _calls(function, name):
    tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == name
    ]


def _assert_handler_uses_derived_actor(function):
    derive_calls = _calls(function, "derive_actor_id")
    assert any(
        len(call.args) == 1
        and isinstance(call.args[0], ast.Name)
        and call.args[0].id == "session_id"
        for call in derive_calls
    ), f"{function.__name__}() must derive actor_id from session_id"

    for helper in ("read_profile", "write_profile_fact"):
        calls = _calls(function, helper)
        assert calls, f"{function.__name__}() must call {helper}()"
        assert all(
            call.args
            and isinstance(call.args[0], ast.Name)
            and call.args[0].id == "actor_id"
            for call in calls
        ), (
            f"{function.__name__}() must pass its derived actor_id "
            f"to every {helper}() call"
        )


def test_actor_id_is_stable_separate_and_opaque():
    """One persona keeps one opaque actor; another persona gets another."""
    assert len(inspect.signature(memory.derive_actor_id).parameters) == 1, (
        "Update derive_actor_id() to accept the backend-issued session_id"
    )

    sarah_session = "verified-subject-123-sarah"
    emma_session = "verified-subject-123-emma"

    try:
        sarah_actor = memory.derive_actor_id(sarah_session)
    except NotImplementedError:
        raise AssertionError(
            "Implement derive_actor_id() at the Module 4.6 TODO in memory.py"
        ) from None
    assert sarah_actor == memory.derive_actor_id(sarah_session)
    assert sarah_actor != memory.derive_actor_id(emma_session)

    assert sarah_session not in sarah_actor
    assert "sarah" not in sarah_actor.lower()
    assert sarah_actor.startswith("customer-")


def test_actor_id_requires_a_backend_session():
    """Missing identity must fail instead of falling into a shared bucket."""
    try:
        memory.derive_actor_id("")
    except NotImplementedError:
        raise AssertionError(
            "Implement derive_actor_id() before testing its missing-session behavior"
        ) from None
    except ValueError:
        pass
    else:
        raise AssertionError(
            "derive_actor_id('') must raise ValueError; do not use a "
            "shared or anonymous fallback for customer memory"
        )


def test_http_chat_uses_the_derived_actor():
    """The HTTP fallback path must read and write the current actor only."""
    _assert_handler_uses_derived_actor(chat.handle_chat)


def test_websocket_chat_uses_the_derived_actor():
    """The Chat UI's primary WebSocket path must use the same boundary."""
    _assert_handler_uses_derived_actor(chat.handle_chat_ws)


def test_chat_no_longer_uses_the_shared_workshop_actor():
    """The intentionally unsafe midpoint must be completely removed."""
    chat_tree = ast.parse(inspect.getsource(chat))
    memory_tree = ast.parse(inspect.getsource(memory))

    imported_or_used = any(
        (
            isinstance(node, ast.alias)
            and node.name == "WORKSHOP_ACTOR_ID"
        )
        or (
            isinstance(node, ast.Name)
            and node.id == "WORKSHOP_ACTOR_ID"
        )
        for node in ast.walk(chat_tree)
    )
    defined = any(
        isinstance(node, ast.Name)
        and isinstance(node.ctx, ast.Store)
        and node.id == "WORKSHOP_ACTOR_ID"
        for node in ast.walk(memory_tree)
    )

    assert not imported_or_used and not defined, (
        "Remove WORKSHOP_ACTOR_ID from memory.py and chat.py after both "
        "handlers use derive_actor_id(session_id)"
    )
