#!/usr/bin/env python3
"""Show how the Cafe culture detector reads Sarah's transactions (Module 1, "How a detector works").

Runs the same inference path the application uses when you choose "Build my dream home profile",
then prints the evidence and the decision in plain words. Read-only: it touches no AWS resources.

    python3 scripts/show-detector.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "api"))

from intelligence.intent_engine import infer_from_transactions  # noqa: E402

THRESHOLD = 10  # the rule in detectors.py: more than 10 cafe payments is a habit

transactions = json.loads((ROOT / "data" / "personas" / "sarah" / "transactions.json").read_text())
cafe = sorted(
    (t for t in transactions if t.get("category") in ("cafe", "coffee")),
    key=lambda t: t["date"],
)
dates = sorted(t["date"] for t in transactions)

print(f"Sarah's transactions: {len(transactions)} ({dates[0]} to {dates[-1]})")
print(f"Cafe payments found:  {len(cafe)}")
for t in cafe:
    print(f"   {t['date']}  {t['merchant']:<28} £{abs(t['amount']):.2f}")
print(f"Rule:                 more than {THRESHOLD} cafe payments means a habit")

attributes, priorities, _ = infer_from_transactions(transactions, "£")
found = next((a for a in attributes if a["label"] == "Cafe culture"), None)
if found:
    print(
        f"Result:               {found['icon']} {found['label']} added to Life DNA, "
        f"{found['evidence']['count']} payments kept as evidence, cafes priority {priorities['cafes']}"
    )
else:
    print("Result:               no Cafe culture attribute")
