"""Fixtures for the management API tests."""

import pytest
from cofy.api import Output, register_outputs


@pytest.fixture()
def demo_outputs():
    """The demo integration of the fixture community offers one ready-made source."""
    register_outputs("demo", [Output(name="demo-balance", module="timeseries", source={"type": "demo_energy_balance"})])
    yield
    register_outputs("demo", [])
