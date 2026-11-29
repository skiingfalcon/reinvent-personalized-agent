"""The "What did you learn about me?" chip is answered from session state, not by the model."""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent / "backend" / "api"))

# config.py creates its DynamoDB resource at import time.
with patch.dict(os.environ, {"AWS_REGION": "us-east-1", "STATE_TABLE": "test-sessions"}):
    with patch("boto3.resource", return_value=MagicMock()):
        import agents.personal_banker as banker


def test_chip_wording_is_a_profile_summary():
    assert banker.is_profile_summary("What did you learn about me?")
    assert not banker.is_profile_summary("Show me what you learned about me in Keynsham homes")
    assert not banker.is_memory_recall("What did you learn about me?")


def test_summary_names_spending_requirements_and_budget():
    context = {
        "currency": "£",
        "budget_ceiling": 321700,
        "attributes": ["Dog owner", "Cafe culture"],
        "constraints": [
            {"label": "Wellsway School", "for": "daughter"},
            {"label": "Keynsham station", "for": "household"},
        ],
    }
    answer = banker.answer_profile_summary(context)
    assert "Dog owner, Cafe culture" in answer
    assert "Wellsway School (daughter), Keynsham station" in answer
    assert "£321,700" in answer
    assert "not explicitly stated" not in answer


def test_summary_with_nothing_known():
    assert "don't know much" in banker.answer_profile_summary({})
