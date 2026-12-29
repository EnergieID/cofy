"""The integrations an integration type declares it requires, and which provide themselves.

An integration's settings can reference resources of kinds that belong to another integration - the EvO setup's
tariffs are tariff resources, which the energy_cost integration provides. Without that integration the kind's type
is left out of what a community may configure, so saving settings that need it calls for the integration to be
there. What an integration requires is declared on its class, next to the templates it provides; one that needs no
configuration of its own - no credentials, only its type - is created automatically, and one that does is left to
the person configuring the community.
"""

from cofy.api import BaseSettingsModel, IntegrationSettings
from pydantic import ValidationError


def required_integrations(settings: type[BaseSettingsModel]) -> set[str]:
    """The types of integration *settings* declares it requires, read from the class its model is built from."""
    model = getattr(settings, "_model", None)
    return set(getattr(model, "requires", ()))


def provided_by_default(type_name: str) -> bool:
    """Whether an integration of *type_name* can be created with no configuration, only its type."""
    settings = IntegrationSettings.registry().get(type_name)
    if settings is None:
        return False
    try:
        settings()
    except ValidationError:
        return False
    return True
