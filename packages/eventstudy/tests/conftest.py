"""Pytest fixtures for the event study tests.

The builders live in ``synthetic.py`` beside this file rather than here, so
test modules can import them by name -- ``from tests.conftest import ...``
collides with the repository-root ``tests`` package.
"""

import pytest

from synthetic import SyntheticMarket


@pytest.fixture
def market() -> SyntheticMarket:
    return SyntheticMarket()
