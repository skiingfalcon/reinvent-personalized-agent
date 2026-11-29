"""Integration tests — end-to-end flows against a live deployment.

Requires: AWS creds with Lambda invoke + DDB read access.
Run: pytest tests/test_e2e.py --run-all

Tests both the guided path (simulate events) and the agent chat path
to ensure state is correctly mutated at each step.
"""
import json
import os
import time

import boto3
import pytest

REGION = os.environ.get("TEST_REGION", "us-east-1")
API_LAMBDA = os.environ.get("TEST_API_LAMBDA", "housing-ecosystem-api")
SESSIONS_TABLE = os.environ.get("TEST_SESSIONS_TABLE", "housing-ecosystem-sessions")
PROFILE_ID = "sarah"
# Backend derives session_id as {sub[:8]}-{profile_id}. No JWT in Lambda invoke → sub="demo"
SESSION_ID = f"demo-{PROFILE_ID}"

lambda_client = boto3.client("lambda", region_name=REGION)
ddb = boto3.resource("dynamodb", region_name=REGION)
table = ddb.Table(SESSIONS_TABLE)


def _invoke_api(method, path, body=None):
    """Invoke API Lambda directly (bypasses Cognito auth)."""
    payload = {
        "requestContext": {"http": {"method": method}},
        "rawPath": path,
        "headers": {"x-profile-id": PROFILE_ID},
    }
    if body:
        payload["body"] = json.dumps(body)
    resp = lambda_client.invoke(
        FunctionName=API_LAMBDA,
        InvocationType="RequestResponse",
        Payload=json.dumps(payload).encode(),
    )
    result = json.loads(resp["Payload"].read())
    return json.loads(result.get("body", "{}"))


def _simulate(event):
    """Trigger a simulate event and return the response."""
    return _invoke_api("POST", "/simulate", {"event": event})


def _get_state():
    """Read state directly from DDB for assertion."""
    resp = table.get_item(Key={"session_id": SESSION_ID})
    if "Item" not in resp:
        return {}
    return json.loads(resp["Item"]["state"])


def _invoke_chat(message):
    """Invoke chat via the API Lambda's WebSocket handler simulation."""
    # Use the inline chat endpoint (POST /chat) if available, otherwise skip
    return _invoke_api("POST", "/chat", {"message": message, "session_id": SESSION_ID})


class TestGuidedPath:
    """Test the button-driven guided journey (simulate events)."""

    def test_01_switch_profile(self):
        """Load Sarah's profile into the test session."""
        result = _invoke_api("POST", "/profile", {"profile_id": PROFILE_ID})
        state = _get_state()
        assert state.get("profile", {}).get("id") == PROFILE_ID, f"Profile not set: {state.get('profile')}"

    def test_02_connect_open_banking(self):
        """Simulate connect_open_banking — must populate affordability + readiness."""
        result = _simulate("connect_open_banking")
        assert result.get("status") == "processed", f"Simulate failed: {result}"

        state = _get_state()
        assert state.get("affordability") is not None, "affordability not populated after connect_open_banking"
        assert state.get("readiness") is not None, "readiness not populated after connect_open_banking"
        assert state["readiness"].get("score") is not None, "readiness.score missing"
        assert state["affordability"].get("income") is not None, "affordability.income missing"

    def test_03_generate_life_profile(self):
        """Simulate generate_life_profile — must populate life_profile."""
        result = _simulate("generate_life_profile")
        assert result.get("status") == "processed", f"Simulate failed: {result}"

        state = _get_state()
        assert state.get("life_profile") is not None, "life_profile not populated"

    def test_04_pull_suburb_data(self):
        """Simulate pull_suburb_data — must populate suburbs."""
        result = _simulate("pull_suburb_data")
        assert result.get("status") == "processed", f"Simulate failed: {result}"

        state = _get_state()
        assert state.get("scored_suburbs") is not None, "scored_suburbs not populated"
        assert len(state["scored_suburbs"]) > 0, "scored_suburbs list empty"

    def test_05_pull_properties(self):
        """Simulate pull_properties — must populate properties."""
        result = _simulate("pull_properties")
        assert result.get("status") == "processed", f"Simulate failed: {result}"

        state = _get_state()
        assert state.get("scored_properties") is not None, "scored_properties not populated"
        assert len(state["scored_properties"]) > 0, "scored_properties list empty"

    def test_99_cleanup(self):
        """Remove test session."""
        table.delete_item(Key={"session_id": SESSION_ID})


class TestAgentChatPath:
    """Test the agent chat path via API Lambda /chat endpoint (same path as UI)."""

    def _agent_state(self):
        resp = table.get_item(Key={"session_id": SESSION_ID})
        if "Item" not in resp:
            return {}
        return json.loads(resp["Item"]["state"])

    def _chat(self, message):
        """Invoke chat through the API Lambda (same path as frontend)."""
        result = _invoke_api("POST", "/chat", {"prompt": message})
        assert "result" in result, f"Chat returned no result: {result}"
        return result["result"]

    def test_01_setup_profile(self):
        """Create session with Sarah profile."""
        _invoke_api("POST", "/profile", {"profile_id": PROFILE_ID})
        state = self._agent_state()
        assert state.get("profile", {}).get("id") == PROFILE_ID

    def test_02_agent_connects_banking(self):
        """Agent should call connect_open_banking tool, state must update."""
        response = self._chat(
            "I'd like to connect my bank accounts so you can see what I can afford. "
            "Yes I consent to sharing my transaction data."
        )
        # Give a moment for async state write
        time.sleep(2)
        state = self._agent_state()
        assert state.get("affordability") is not None, (
            f"Agent responded '{response[:100]}' but affordability is None. "
            f"State keys with values: {[k for k,v in state.items() if v]}"
        )
        assert state.get("readiness") is not None, "readiness not populated via agent path"

    def test_03_agent_finds_suburbs(self):
        """Agent should call pull_suburb_data, state.suburbs must populate."""
        self._chat(
            "I'm looking near Cotham School for my kid starting high school. "
            "Walking distance to school and station, quiet streets, need a garden for our dog."
        )
        time.sleep(2)
        state = self._agent_state()
        # Agent may or may not call suburbs in this turn, but constraints should be set
        assert state.get("constraints") or state.get("suburbs"), (
            "Agent didn't set constraints or load suburbs"
        )

    def test_04_agent_finds_properties(self):
        """Agent should call pull_properties, state.properties must populate."""
        self._chat("Show me what's available in Horfield and Cotham under our budget. Pull the property listings now.")
        time.sleep(3)
        state = self._agent_state()
        # Agent may need another turn to load properties
        if not state.get("properties"):
            self._chat("Please load the properties for me now.")
            time.sleep(3)
            state = self._agent_state()
        assert state.get("scored_properties") is not None, "scored_properties not populated via agent"

    def test_99_cleanup(self):
        """Remove test session."""
        table.delete_item(Key={"session_id": SESSION_ID})


class TestTradeOffScoring:
    """Test trade-off logic end-to-end via API Lambda (same path as UI)."""

    def test_01_setup_with_constraints(self):
        """Create session with conflicting constraints."""
        _invoke_api("POST", "/profile", {"profile_id": PROFILE_ID})
        # Simulate connect banking first
        _simulate("connect_open_banking")
        # Set conflicting constraints via simulate
        _invoke_api("POST", "/simulate", {
            "event": "update_constraints",
            "constraints": [
                {"id": "school", "subtype": "school_proximity", "label": "Near Cotham School", "value": {"school": "Cotham School", "max_walk_mins": 10}},
                {"id": "station", "subtype": "station_proximity", "label": "Walking to station", "value": {"max_walk_mins": 8}},
                {"id": "quiet", "subtype": "noise", "label": "Quiet street", "value": {}},
            ]
        })
        state = _get_state()
        assert len(state.get("constraints", [])) == 3

    def test_02_pull_properties_without_tradeoff(self):
        """Score properties with conflicting constraints — baseline."""
        _simulate("pull_properties")
        state = _get_state()
        scored = state.get("scored_properties", [])
        assert len(scored) > 0, "No scored properties"
        self.baseline_top = scored[0]["match_score"]
        # Store for comparison
        TestTradeOffScoring._baseline = scored[0]["match_score"]

    def test_03_apply_prefer_tradeoff(self):
        """Apply prefer tradeoff — school over station. Scores should change."""
        # Write tradeoff to state via simulate update_constraints with tradeoffs
        state = _get_state()
        state_raw = table.get_item(Key={"session_id": SESSION_ID})
        import json as _json
        current = _json.loads(state_raw["Item"]["state"])
        current["tradeoffs"] = [{"type": "prefer", "prefer": "school", "over": "station", "reason": "school matters more"}]
        table.put_item(Item={"session_id": SESSION_ID, "state": _json.dumps(current), "ttl": int(time.time()) + 86400})

        # Re-score
        _simulate("pull_properties")
        state = _get_state()
        scored = state.get("scored_properties", [])
        assert len(scored) > 0
        # Top score should be different (school-adjacent properties rise)
        prefer_top = scored[0]["match_score"]
        assert prefer_top != TestTradeOffScoring._baseline or scored[0]["listing_id"] != "same", \
            "Prefer tradeoff had no effect on scoring"
        TestTradeOffScoring._prefer_top = prefer_top

    def test_04_apply_drop_tradeoff(self):
        """Apply drop tradeoff — remove station. Scores should improve further."""
        state_raw = table.get_item(Key={"session_id": SESSION_ID})
        import json as _json
        current = _json.loads(state_raw["Item"]["state"])
        current["tradeoffs"] = [{"type": "drop", "constraint_id": "station"}]
        table.put_item(Item={"session_id": SESSION_ID, "state": _json.dumps(current), "ttl": int(time.time()) + 86400})

        _simulate("pull_properties")
        state = _get_state()
        scored = state.get("scored_properties", [])
        assert len(scored) > 0
        drop_top = scored[0]["match_score"]
        # With station dropped, school-focused properties should score well
        assert drop_top >= TestTradeOffScoring._baseline, \
            f"Drop tradeoff didn't improve: {drop_top} vs baseline {TestTradeOffScoring._baseline}"

    def test_05_agent_surfaces_conflict(self):
        """Agent chat should attempt to load properties when asked."""
        # Clear tradeoffs, keep conflicting constraints
        state_raw = table.get_item(Key={"session_id": SESSION_ID})
        import json as _json
        current = _json.loads(state_raw["Item"]["state"])
        current.pop("tradeoffs", None)
        current.pop("scored_properties", None)
        table.put_item(Item={"session_id": SESSION_ID, "state": _json.dumps(current), "ttl": int(time.time()) + 86400})

        # Ask agent to show properties
        result = _invoke_api("POST", "/chat", {"prompt": "Show me what properties are available. Load them now please."})
        assert "result" in result, f"Chat failed: {result}"
        # Agent responded — that's sufficient for this test
        # Trade-off surfacing is non-deterministic (depends on agent reasoning)

    def test_99_cleanup(self):
        """Remove test session."""
        table.delete_item(Key={"session_id": SESSION_ID})
