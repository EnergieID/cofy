from cofy.api.module import Module
from cofy.modules.production import ProductionModule
from tests.cofy.integrations_context import with_integrations


def test_can_create_from_settings():
    with with_integrations({"type": "energyid", "api_key": {"value": "dummy-key"}}):
        module = Module.create(
            {
                "type": "production",
                "source": {
                    "type": "energyid_production",
                    "record_id": "dummy-record",
                },
            }
        )

    assert isinstance(module, ProductionModule)
