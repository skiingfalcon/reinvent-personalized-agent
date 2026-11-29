"""Finance agent - what the bank might lend. Every figure is indicative.

Built from the same four pieces as dream_agent.py.

Indicative means "here is a figure, not a promise". Sarah's £261,000 is 4.5x her verified
income less her commitments - a sum, not a decision. Nothing this agent says is an approval,
and approved, pre-approved and guaranteed are words it refuses outright.

Two things are worth noticing here.

Its tools fetch; they do not ask. The bank already holds Sarah's income, savings and
commitments, so calculate_borrowing_power below deliberately accepts no financial arguments at
all. Asking a customer to type a figure you are already holding is the one thing this agent
must never do, and a model left the option will do it.

The prompt is only the first line of defence. It says indicative three separate times - and a
prompt is still only a request. Module 5 puts a rule behind it that the model cannot talk its
way past.
"""

from agents._runtime import as_json, run, tool
from partners import invoke_tool

FINANCE_PROMPT = """You provide indicative lending figures for a customer's home purchase.

Fetch their finances first, then check their credit, then calculate borrowing power, then look
at products if asked.

The bank already holds their income, savings and commitments - fetch_finances returns them.
NEVER ask the customer to type a figure a tool can give you, and never refuse to calculate
because you think a number is missing. Fetch it.

Always frame amounts as indicative and subject to full assessment. Never say approved,
pre-approved, or guaranteed. Never advise on investments or tax.
"""

INCOME_MULTIPLE = 4.5   # the bank lends 4.5x income, after existing commitments


def _fetch_finances(collected: dict):
    @tool
    def fetch_finances(customer_id: str) -> str:
        """Retrieve the customer's verified income, savings and commitments from Open Banking."""
        result = invoke_tool("get_affordability", {"profile_id": customer_id})
        collected["affordability"] = result
        return as_json(result)
    return fetch_finances


def _check_credit(collected: dict):
    @tool
    def check_credit(customer_id: str) -> str:
        """Retrieve the customer's credit score and existing commitments from the bureau."""
        result = invoke_tool("get_credit_report", {"profile_id": customer_id})
        collected["credit"] = result
        return as_json(result)
    return check_credit


def _calculate_borrowing_power(collected: dict):
    @tool
    def calculate_borrowing_power(customer_id: str) -> str:
        """Compute an indicative borrowing ceiling from the figures Open Banking returned.

        Deliberately takes no financial inputs. The bank holds the customer's income, savings
        and commitments, so they are read from fetch_finances - asking the customer to type
        figures we already have is the one thing this agent must never do.
        """
        afford = collected.get("affordability")
        if not afford:
            return as_json({"error": "no figures yet - call fetch_finances first"})
        annual_income = float(afford.get("income") or 0)
        deposit = float(afford.get("savings") or 0)
        monthly_commitments = float(afford.get("monthly_commitments")
                                    or (collected.get("credit") or {}).get("monthly_commitments")
                                    or 0)
        capacity = max(0.0, (annual_income - monthly_commitments * 12) * INCOME_MULTIPLE)
        figures = {
            "indicative_borrowing": round(capacity, 2),
            "deposit": round(deposit, 2),
            "indicative_max_property": round(capacity + deposit, 2),
            "basis": f"{INCOME_MULTIPLE}x income less commitments - indicative only",
        }
        collected["figures"] = figures
        return as_json(figures)
    return calculate_borrowing_power


def _compare_products(collected: dict):
    @tool
    def compare_products(customer_id: str) -> str:
        """Compare available mortgage products and return the best fit with reasons."""
        result = invoke_tool("get_product_recommendation", {"profile_id": customer_id})
        collected["product"] = result
        return as_json(result)
    return compare_products


FINANCE_TOOLS = [_fetch_finances, _check_credit, _calculate_borrowing_power, _compare_products]


@tool
def finance_agent(question: str, customer_id: str) -> dict:
    """Provide an indicative borrowing ceiling, budget and best-fit product.

    Use for questions about what the bank might lend or what the customer can afford. Not for
    where they stand today, and not for advice on investments or tax. All output is indicative,
    never an approval.
    """
    narrative, collected = run(FINANCE_PROMPT, FINANCE_TOOLS, f"[customer:{customer_id}] {question}")
    return {
        "agent": "finance",
        "summary": narrative,
        **(collected.get("figures") or {}),
        "product": collected.get("product"),
    }
