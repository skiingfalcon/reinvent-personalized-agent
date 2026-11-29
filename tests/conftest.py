"""
Pytest configuration — separates unit tests from integration/smoke tests.

Usage:
  pytest tests/                          # runs only unit tests (default)
  pytest tests/ --run-all                # runs everything including integration/smoke
"""
import pytest

# test_e2e.py calls the live API Lambda and fires /simulate events at the demo sessions, so a bare
# `pytest` must never collect it: it would rewrite the customer state the modules depend on.
collect_ignore_glob = ["test_integration.py", "test_smoke.py", "test_e2e.py"]


def pytest_addoption(parser):
    parser.addoption("--run-all", action="store_true", default=False, help="Run all tests including integration/smoke")


def pytest_collect_file(parent, file_path):
    if parent.config.getoption("--run-all"):
        return None  # let default collection handle it
    if "integration" in file_path.name or "smoke" in file_path.name:
        return None  # skip these files entirely
