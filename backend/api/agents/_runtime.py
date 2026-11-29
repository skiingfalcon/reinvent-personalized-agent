"""Shared plumbing for every specialist. Nothing here needs changing during the workshop.

When Strands is missing - which is the case when you run the unit tests locally - the
stand-in Agent below takes its place so the modules still import. That stand-in raises the
moment anything tries to invoke it, on purpose: a test that passed without ever reaching a
model would be telling you nothing. So the tests check prompts, toolsets and return shapes
instead of model output.
"""

import json
import os

try:
    from strands import Agent, tool
    STRANDS_AVAILABLE = True
except ImportError:  # pragma: no cover
    STRANDS_AVAILABLE = False

    def tool(fn):
        """Stand-in for the Strands @tool decorator."""
        fn.is_tool = True
        return fn

    class Agent:  # noqa: D101
        def __init__(self, system_prompt: str = "", tools: list | None = None, model: str = ""):
            self.system_prompt, self.tools, self.model = system_prompt, tools or [], model

        def __call__(self, question: str):
            raise RuntimeError(
                "Strands is not installed - this agent cannot be invoked. "
                "Unit tests should assert on prompts, toolsets and contracts, not on model output."
            )


# Use the app's own model resolution so agents and chat cannot drift onto different models.
try:
    from config import BEDROCK_MODEL_ID as MODEL_ID
except ImportError:  # pragma: no cover - standalone import for unit tests
    MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "")  # config.py holds the only fallback


def run(prompt: str, tools: list, question: str) -> tuple[str, dict]:
    """Build a scoped agent, ask it the question, return (what it said, what its tools found).

    An agent answers in prose, but the app needs the figures behind the prose. So every tool
    writes what it produced into `collected` on the way past. A key missing from `collected`
    means the agent never called that tool - worth knowing, so nothing fills it in.
    """
    collected: dict = {}
    agent = Agent(system_prompt=prompt, tools=[t(collected) for t in tools], model=MODEL_ID)
    result = agent(question)
    return str(result), collected


def as_json(payload) -> str:
    """Tools return strings to the model. Keep it compact and parseable."""
    return json.dumps(payload, default=str)
