# Tests

Run tests separately (mock isolation):

```bash
# Unit tests (69 tests)
python3 -m pytest tests/test_unit.py -q

# Integration tests (19 tests)
python3 -m pytest tests/test_integration.py -q

# Both (use --forked if pytest-forked installed, otherwise run separately)
python3 -m pytest tests/test_unit.py -q && python3 -m pytest tests/test_integration.py -q
```
