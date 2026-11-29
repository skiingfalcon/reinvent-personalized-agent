"""Cache — don't recompute what hasn't changed.

Computes a hash of scoring inputs (constraints + priorities). If the hash
hasn't changed since last score, skip re-scoring entirely.

WHY: Scoring reads from DDB (suburbs table) on every call. With caching,
repeat requests with unchanged constraints return instantly.

EXPORTED:
  compute_hash(constraints, priorities) → str
  is_stale(state)                       → bool (has input changed?)
  save(state)                           → write current hash to state
  invalidate(state)                     → force next score to run
"""
import hashlib
import json


def compute_hash(constraints: list, priorities: dict) -> str:
    """Compute a deterministic hash of scoring inputs.

    WHY: We need to detect when constraints or priorities change so we know
    to re-score. The hash is computed from sorted JSON to ensure stability
    regardless of key order or list insertion order.
    """
    payload = json.dumps({"c": sorted(constraints, key=lambda x: x.get("id", "")), "p": sorted(priorities.items())}, sort_keys=True)
    return hashlib.md5(payload.encode()).hexdigest()[:12]


def is_stale(state: dict) -> bool:
    """Check if scoring inputs have changed since last computation.

    Returns True if re-scoring is needed (hash differs or no cached hash).
    """
    constraints = state.get("constraints") or []
    priorities = (state.get("life_profile") or {}).get("priorities") or {}
    current_hash = compute_hash(constraints, priorities)
    cached_hash = state.get("_score_hash")
    return current_hash != cached_hash


def save(state: dict) -> None:
    """Save the current scoring hash to state after a successful score run."""
    constraints = state.get("constraints") or []
    priorities = (state.get("life_profile") or {}).get("priorities") or {}
    state["_score_hash"] = compute_hash(constraints, priorities)


def invalidate(state: dict) -> None:
    """Force next scoring call to re-run by clearing the cached hash."""
    state.pop("_score_hash", None)
