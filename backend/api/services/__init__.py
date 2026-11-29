"""Services — REST API handlers, one per domain."""
from services.state import handle_get_state, handle_list_profiles, handle_switch_profile
from services.simulate import handle_simulate
from services.consent import handle_consent  # noqa: F401 - re-exported for index.py
from services.search import handle_search
from services.settings import handle_dismiss, handle_settings, handle_health, handle_metrics
