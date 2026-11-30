"""Transaction detectors - deterministic inference from behavior.

A detector is a pure function: transactions in, one attribute plus its evidence out, or None.
No model call. Keeping inference deterministic is what makes the evidence trail exact rather
than plausible, and it is what survives an audit.

Ported from the housing demo's intent engine and reshaped for this workshop: each detector now
returns its own result instead of mutating shared lists, so it can be tested in isolation.

All twelve are implemented. Module 1 walks through cafe_culture as the worked example.
"""

# Default priority weights. Detectors raise these; they never lower them.
BASE_PRIORITIES = {
    "schools": 30, "commute": 50, "nature": 50,
    "safety": 60, "cafes": 50, "community": 50,
}


def _category_totals(transactions: list) -> dict:
    """Sum transaction amounts by spending category."""
    totals: dict = {}
    for t in transactions:
        totals[t["category"]] = totals.get(t["category"], 0) + t["amount"]
    return totals


def _evidence(txns: list, limit: int = 3) -> dict:
    """Build the standard evidence payload from the transactions that drove a detection."""
    return {
        "count": len(txns),
        "total": abs(sum(t["amount"] for t in txns)),
        "samples": [
            {"merchant": t["merchant"], "amount": t["amount"], "date": t["date"]}
            for t in txns[:limit]
        ],
    }


def _attribute(label: str, source: str, txns: list, raises: dict | None = None, limit: int = 3) -> dict:
    """Assemble a detector result. Every detector returns this shape."""
    return {
        "label": label,
        "source": source,
        "evidence": _evidence(txns, limit=limit),
        "raises": raises or {},
    }


# --- Implemented detectors (your reference) ----------------------------------

def pet_owner(transactions: list, currency: str = "$") -> dict | None:
    """Detect pet ownership from veterinary and pet retail spending."""
    categories = _category_totals(transactions)
    if categories.get("pets", 0) >= 0:
        return None
    txns = [t for t in transactions if t["category"] == "pets"]
    merchants = [t["merchant"] for t in txns if any(k in t["merchant"].lower() for k in ("pet", "vet"))]
    return _attribute("Dog owner", ", ".join(merchants[:2]), txns, {"nature": 80})


def active_lifestyle(transactions: list, currency: str = "$") -> dict | None:
    """Detect an active lifestyle from gym and fitness spending."""
    spend = _category_totals(transactions).get("fitness", 0)
    if abs(spend) <= 30:
        return None
    txns = [t for t in transactions if t["category"] == "fitness"]
    return _attribute("Active lifestyle", f"{currency}{abs(spend):,.0f}/mo", txns, {"nature": 70})


def transit_commuter(transactions: list, currency: str = "$") -> dict | None:
    """Detect a transit commuter from recurring transit fares or a season pass."""
    txns = [
        t for t in transactions
        if t["category"] == "transport"
        and any(k in t["merchant"].lower() for k in ("bart", "transit", "rail", "metro", "muni"))
    ]
    if len(txns) < 3:
        return None
    return _attribute("Transit commuter", f"{len(txns)} transit payments", txns, {"commute": 85})


python3 -m pytest tests/test_property_agent.py tests/test_routing.pyafe_culture(transactions: list, currency: str = "$") -> dict | None:
    """Detect a cafe habit from frequent coffee-shop transactions."""
    txns = [
        transaction for transaction in transactions
        if transaction.get("category") in ("cafe", "coffee")
    ]
    if len(txns) <= 10:
        return None
    return _attribute(
        "Cafe culture",
        f"{len(txns)} cafe purchases",
        txns,
        {"cafes": 85},
    )


def childcare(transactions: list, currency: str = "$") -> dict | None:
    """Detect school-age or younger children from childcare and school payments."""
    txns = [t for t in transactions if t.get("category") in ("childcare", "school")]
    if not txns:
        return None
    return _attribute("Has children", "Childcare and school payments", txns, {"schools": 90, "safety": 80})


def nightlife(transactions: list, currency: str = "$") -> dict | None:
    """Detect a nightlife pattern from late-night and bar spending."""
    txns = [t for t in transactions if t.get("category") == "nightlife"]
    if len(txns) <= 5:
        return None
    return _attribute("Nightlife", f"{len(txns)} evenings out", txns, {"community": 75})


def homeowner(transactions: list, currency: str = "$") -> dict | None:
    """Detect an existing homeowner from a recurring mortgage payment."""
    if _category_totals(transactions).get("mortgage", 0) >= 0:
        return None
    txns = [t for t in transactions if t["category"] == "mortgage"]
    return _attribute("Homeowner", "Mortgage payment detected", txns, limit=2)


def frequent_diner(transactions: list, currency: str = "$") -> dict | None:
    """Detect frequent dining out from restaurant transactions."""
    txns = [t for t in transactions if t.get("category") == "dining"]
    if len(txns) <= 8:
        return None
    return _attribute("Frequent diner", f"{len(txns)} restaurant visits", txns,
                      {"cafes": 80, "community": 70})


def car_owner(transactions: list, currency: str = "$") -> dict | None:
    """Detect car ownership from fuel transactions."""
    txns = [
        t for t in transactions
        if any(k in t.get("merchant", "").lower()
               for k in ("fuel", "petrol", "gas", "shell", "chevron", "bp"))
    ]
    if not txns:
        return None
    return _attribute("Car owner", f"{len(txns)} fuel purchases", txns)


def well_insured(transactions: list, currency: str = "$") -> dict | None:
    """Detect existing insurance cover from recurring premium payments."""
    txns = [t for t in transactions if t.get("category") == "insurance"]
    if not txns:
        return None
    return _attribute("Insured", f"{len(txns)} premium payments", txns)


def works_from_home(transactions: list, currency: str = "$") -> dict | None:
    """Detect a work-from-home pattern from weekday daytime local spend without commuting."""
    commute = [t for t in transactions if t.get("category") == "transport"]
    local = [t for t in transactions if t.get("category") in ("coffee", "groceries")]
    if len(commute) > 4 or len(local) < 12:
        return None
    return _attribute("Works from home", "Local weekday spend, minimal commuting", local,
                      {"community": 70})


def savings_discipline(transactions: list, currency: str = "$") -> dict | None:
    """Detect consistent saving behavior.

    Fires when recurring transfers to a savings or investment account exceed 10 percent of
    monthly credits in at least 3 of the last 3 months.

    Return the same shape as pet_owner: use _attribute(...) so the contributing transactions
    are carried as evidence. Return None when the pattern is absent.

    """
    if not transactions:
        return None

    month_indexes = []
    for transaction in transactions:
        try:
            year, month = (int(part) for part in transaction["date"][:7].split("-"))
        except (KeyError, TypeError, ValueError):
            continue
        month_indexes.append(year * 12 + month)
    if not month_indexes:
        return None

    latest_month = max(month_indexes)
    earliest_month = latest_month - 2
    monthly_credits: dict = {}
    monthly_savings: dict = {}
    savings_by_month: dict = {}

    for transaction in transactions:
        try:
            year, month = (int(part) for part in transaction["date"][:7].split("-"))
        except (KeyError, TypeError, ValueError):
            continue
        month_index = year * 12 + month
        if month_index < earliest_month or month_index > latest_month:
            continue

        amount = transaction.get("amount", 0)
        if amount > 0:
            monthly_credits[month_index] = monthly_credits.get(month_index, 0) + amount

        is_savings = transaction.get("category") in (
            "savings_transfer",
            "investment",
            "investment_transfer",
        )
        if is_savings and transaction.get("recurring", True):
            monthly_savings[month_index] = monthly_savings.get(month_index, 0) + abs(amount)
            savings_by_month.setdefault(month_index, []).append(transaction)

    qualifying_months = {
        month_index
        for month_index, savings in monthly_savings.items()
        if monthly_credits.get(month_index, 0) > 0
        and savings > monthly_credits[month_index] * 0.10
    }
    if len(qualifying_months) < 3:
        return None

    evidence = [
        transaction
        for month_index in sorted(qualifying_months)
        for transaction in savings_by_month[month_index]
    ]
    monthly_average = sum(monthly_savings[month] for month in qualifying_months) / len(qualifying_months)
    return _attribute(
        "Disciplined saver",
        f"{currency}{monthly_average:,.0f}/mo consistent",
        evidence,
    )


# --- Registry ----------------------------------------------------------------

DETECTORS = [
    pet_owner, active_lifestyle, transit_commuter, cafe_culture, childcare,
    nightlife, homeowner, frequent_diner, car_owner, well_insured,
    works_from_home, savings_discipline,
]


def run_detectors(transactions: list, currency: str = "$") -> tuple[list, dict]:
    """Run every detector. Returns (attributes, priorities).

    A detector that raises NotImplementedError is skipped, so an unimplemented exercise does
    not break the whole profile.
    """
    attributes, priorities = [], dict(BASE_PRIORITIES)
    for detector in DETECTORS:
        try:
            result = detector(transactions, currency)
        except NotImplementedError:
            continue
        if result is None:
            continue
        attributes.append(result)
        for key, value in result.get("raises", {}).items():
            priorities[key] = max(priorities.get(key, 0), value)
    return attributes, priorities
