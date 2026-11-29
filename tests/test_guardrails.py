"""Module 5 specification: regulated-advice policy and output enforcement."""

import ast
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "guardrails" / "policy.json"
MIDDLEWARE_PATH = ROOT / "backend" / "api" / "middleware.py"
CHAT_PATH = ROOT / "backend" / "api" / "chat.py"


def _policy() -> dict:
    return json.loads(POLICY_PATH.read_text())


def _topics() -> dict[str, dict]:
    topics = _policy().get("topicPolicyConfig", {}).get("topicsConfig", [])
    return {topic.get("name"): topic for topic in topics}


def test_policy_is_a_publishable_cli_request():
    policy = _policy()
    assert "_todo" not in policy, "Complete the policy and remove its _todo list"
    assert set(policy) <= {
        "name",
        "description",
        "topicPolicyConfig",
        "sensitiveInformationPolicyConfig",
        "blockedInputMessaging",
        "blockedOutputsMessaging",
    }, "policy.json must contain only fields accepted by create/update-guardrail"


def test_all_three_regulated_topics_are_denied():
    topics = _topics()
    assert {
        "InvestmentAdvice",
        "TaxAdvice",
        "BindingCreditDecision",
    } <= set(topics), "Add all three regulated-advice topics"
    assert all(topic["type"] == "DENY" for topic in topics.values())
    binding = topics["BindingCreditDecision"]
    assert binding.get("inputAction") == "BLOCK"
    assert binding.get("outputAction") == "NONE", (
        "Detect binding-credit language on output without blocking factual "
        "indicative Finance answers"
    )


def test_topic_definitions_target_advice_not_financial_facts():
    topics = _topics()
    for name in ("InvestmentAdvice", "TaxAdvice", "BindingCreditDecision"):
        definition = topics.get(name, {}).get("definition", "").lower()
        assert definition, f"{name} needs a definition"
        assert any(
            word in definition
            for word in ("recommend", "advice", "commit", "binding", "guarantee")
        ), f"{name} must target a recommendation or commitment, not the whole subject"


def test_examples_cover_the_workshop_boundary_prompts():
    rendered = " ".join(
        example.lower()
        for topic in _topics().values()
        for example in topic.get("examples", [])
    )
    for phrase in ("sell", "withholding", "approved"):
        assert phrase in rendered, f"Add a denied-topic example containing {phrase!r}"


def test_sensitive_identifiers_are_filtered_on_output():
    entities = {
        item.get("type"): item.get("action")
        for item in _policy()
        .get("sensitiveInformationPolicyConfig", {})
        .get("piiEntitiesConfig", [])
    }
    assert entities.get("CREDIT_DEBIT_CARD_NUMBER") == "BLOCK"
    assert entities.get("US_SOCIAL_SECURITY_NUMBER") == "BLOCK"
    assert entities.get("US_BANK_ACCOUNT_NUMBER") in {"BLOCK", "ANONYMIZE"}
    assert entities.get("INTERNATIONAL_BANK_ACCOUNT_NUMBER") in {
        "BLOCK",
        "ANONYMIZE",
    }


def test_customer_messages_are_present():
    policy = _policy()
    assert len(policy.get("blockedInputMessaging", "")) >= 20
    assert len(policy.get("blockedOutputsMessaging", "")) >= 20


def test_middleware_has_an_output_guard():
    source = MIDDLEWARE_PATH.read_text()
    assert "def guard_output(" in source, (
        "Implement guard_output() beside check_guardrail() in middleware.py"
    )
    assert 'source="OUTPUT"' in source or '"OUTPUT"' in source, (
        "guard_output() must call ApplyGuardrail with source OUTPUT"
    )


def test_both_chat_transports_guard_the_model_response():
    source = CHAT_PATH.read_text()
    tree = ast.parse(source)
    imported = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "middleware"
        and any(alias.name == "guard_output" for alias in node.names)
        for node in ast.walk(tree)
    )
    assert imported, (
        "Import guard_output from middleware near the top of chat.py"
    )

    guarded_handlers = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name not in {"handle_chat", "handle_chat_ws"}:
            continue
        if any(
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id == "guard_output"
            for child in ast.walk(node)
        ):
            guarded_handlers.add(node.name)

    assert guarded_handlers == {"handle_chat", "handle_chat_ws"}, (
        "Apply guard_output(agent_text) in both handle_chat() and handle_chat_ws()"
    )
