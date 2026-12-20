"""Instellingen voor de tests die v0.5 laten rekenen."""

import pytest


@pytest.fixture
def expected_lingering_timers() -> bool:
    """De tijdpatronen van v0.5 laten timers staan; dat is hier geen fout."""
    return True
