"""PFM agent - where the customer stands today, using only their own money.

PFM is personal financial management: money in, money out, what is left, and how ready that
makes somebody to buy. Built from the same four pieces as dream_agent.py.

The number this agent exists to produce is readiness, out of 100. Everyone starts at 40, then:
+25 if more than 15% of income survives the month, +15 for a real savings habit, +20 for an
existing mortgage. It matters well beyond this file - the orchestrator compares readiness
against 40 and 70 to decide which specialists a customer can reach at all. Sarah sits at 95 and
can be shown homes. Emma sits at 55 and cannot.

The line this agent must not cross: it reports what the customer's own accounts say. What the
bank would lend belongs to finance_agent, and what somebody ought to do with their money
belongs to a licensed adviser. Module 5 puts a guardrail on that line, and it can only do so
because the line already exists here.
"""

from agents._runtime import as_json, run, tool
from partners import invoke_tool

PFM_PROMPT = """You describe a customer's current financial position from their own accounts.

Fetch their transactions, then analyse their cashflow and readiness.

State facts: income, outgoings, surplus, savings behavior, readiness to buy. You never
recommend a product, never say what the bank will lend, and never advise on investments or
tax - if asked, say that needs a licensed adviser and offer to hand off.
"""

READINESS_FLOOR, READINESS_CEILING = 0, 100
SURPLUS_HEALTHY = 0.15   # 15% of income left over each month counts as healthy


def _fetch_transactions(collected: dict):
    @tool
    def fetch_transactions(customer_id: str) -> str:
        """Retrieve the customer's transaction history from their Open Banking provider."""
        result = invoke_tool("get_open_banking_data", {"profile_id": customer_id})
        collected["transactions"] = result.get("transactions", [])
        return as_json({"count": len(collected["transactions"])})
    return fetch_transactions


def _assess_position(collected: dict):
    @tool
    def assess_position() -> str:
        """Analyse cashflow and score readiness to buy. Call fetch_transactions first."""
        txns = collected.get("transactions") or []
        if not txns:
            return as_json({"error": "no transactions - call fetch_transactions first"})

        credits = [t["amount"] for t in txns if t["amount"] > 0]
        debits = [t["amount"] for t in txns if t["amount"] < 0]
        monthly_in = sum(credits) / 3 if credits else 0
        monthly_out = abs(sum(debits)) / 3 if debits else 0
        surplus = monthly_in - monthly_out
        saving = [t for t in txns if t.get("category") == "savings_transfer"]

        score = 40
        if monthly_in and surplus / monthly_in > SURPLUS_HEALTHY:
            score += 25
        if saving:
            score += 15
        if any(t.get("category") == "mortgage" for t in txns):
            score += 20   # already owns a home: equity, plus a track record of repaying

        position = {
            "readiness": max(READINESS_FLOOR, min(READINESS_CEILING, score)),
            "monthly_income": round(monthly_in, 2),
            "monthly_outgoings": round(monthly_out, 2),
            "monthly_surplus": round(surplus, 2),
            "has_savings_habit": bool(saving),
        }
        collected["position"] = position
        return as_json(position)
    return assess_position


PFM_TOOLS = [_fetch_transactions, _assess_position]


@tool
def pfm_agent(question: str, customer_id: str) -> dict:
    """Describe the customer's current financial position and readiness to buy.

    Use for questions about where they stand, what they earn or save, or whether they are
    ready. Not for what the bank will lend.
    """
    narrative, collected = run(PFM_PROMPT, PFM_TOOLS, f"[customer:{customer_id}] {question}")
    return {"agent": "pfm", "summary": narrative, **(collected.get("position") or {})}
