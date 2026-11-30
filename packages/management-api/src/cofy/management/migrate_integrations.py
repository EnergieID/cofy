"""Moves the credentials of every source in a directory of community configs into the community's integrations.

A one-off for the configs written before integrations existed. Each source's connection settings become an
integration, shared by every source with the same ones and holding the secrets they referenced; sources of integrations
without settings, and community data belonging to an integration, get one too. Secrets end up in their integration,
so the list of secrets goes; one nothing referenced is reported and dropped. Run it with the communities directory:

    python -m cofy.management.migrate_integrations /path/to/communities
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import yaml
from cofy.api import finalize
from cofy.api.cofy_api import CofyAPISettings
from cofy.modules.discovery import discover_all_types

# Every installed type, which a migrated config is checked against.
discover_all_types()

# The integration of each source type, and the fields of the source that move into it.
SOURCES: dict[str, tuple[str, tuple[str, ...]]] = {
    "entsoe_day_ahead": ("entsoe", ("api_key",)),
    "energyid_production": ("energyid", ("api_key",)),
    "ned_production_forecast": ("ned", ("api_key",)),
    "evo_allocation": ("evo", ("credentials", "base_url")),
    "evo_forecast": ("evo", ("credentials", "base_url")),
    "acc_forecast": ("acc", ("credentials", "base_url")),
    "elia_solar_forecast": ("elia", ()),
    "energy_cost": ("energy_cost", ()),
    "demo_price": ("demo", ()),
    "demo_production": ("demo", ()),
    "demo_ratio": ("demo", ()),
    "demo_energy_balance": ("demo", ()),
    "demo_boundary": ("demo", ()),
    "demo_members": ("demo", ()),
}

# The integration each kind of community data belongs to.
DATA: dict[str, str] = {"tariff": "energy_cost", "evo_setup": "evo"}


def migrate(config: dict[str, Any]) -> list[str]:
    """Move *config*'s connection settings and secrets into integrations, in place; the secrets nothing used.

    Raises `ValueError` when it already has integrations, or a source names a secret it doesn't have."""
    if "integrations" in config:
        raise ValueError("it already has integrations")
    secrets = {secret["name"]: secret for secret in config.pop("secrets", [])}
    used: set[str] = set()
    integrations: list[dict[str, Any]] = []

    def inline(value: Any) -> Any:
        if isinstance(value, dict) and value.get("type") == "secret":
            if value["name"] not in secrets:
                raise ValueError(f"it references the unknown secret {value['name']!r}")
            used.add(value["name"])
            return {key: secrets[value["name"]][key] for key in ("value", "encrypted") if key in secrets[value["name"]]}
        return value

    def integration_for(settings: dict[str, Any]) -> str:
        for integration in integrations:
            if {key: value for key, value in integration.items() if key != "name"} == settings:
                return integration.get("name", integration["type"])
        taken = {integration.get("name", integration["type"]) for integration in integrations}
        name, number = settings["type"], 2
        while name in taken:
            name, number = f"{settings['type']}-{number}", number + 1
        integrations.append(settings if name == settings["type"] else {**settings, "name": name})
        return name

    def visit(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            for item in list(value.values()):
                visit(item)
            if value.get("type") in SOURCES and "integration" not in value:
                integration, fields = SOURCES[value["type"]]
                settings = {field: inline(value.pop(field)) for field in fields if field in value}
                name = integration_for({"type": integration, **settings})
                if name != integration:
                    value["integration"] = {"name": name}

    resources = config.get("resources", [])
    visit(config.get("modules", []))
    visit([resource.get("value") for resource in resources])
    for resource in resources:
        integration = DATA.get(resource.get("type"))
        if integration is not None and not any(item["type"] == integration for item in integrations):
            integrations.append({"type": integration})

    if integrations:
        config["integrations"] = integrations
    return sorted(set(secrets) - used)


def migrate_file(path: Path) -> list[str] | None:
    """Migrate the community config at *path*, raising its revision; the secrets nothing used, which are dropped, or
    None when there was nothing to migrate."""
    original = yaml.safe_load(path.read_text())
    config = copy.deepcopy(original)
    unused = migrate(config)
    if config == original:
        return None
    config["revision"] = (config.get("revision") or 0) + 1
    # Refused, and left as it was, if it isn't a valid config afterwards.
    finalize()
    CofyAPISettings.model_validate(config)
    path.write_text(yaml.safe_dump(config, sort_keys=True))
    return unused


def main(directory: str) -> None:
    for path in sorted(Path(directory).glob("*.yaml")):
        try:
            unused = migrate_file(path)
        except Exception as exc:  # noqa: BLE001 - reported per file, so the others still migrate
            print(f"{path.name}: not migrated, {exc}", file=sys.stderr)
            continue
        if unused is None:
            print(f"{path.name}: unchanged")
        else:
            print(f"{path.name}: migrated" + (f", dropped unused secrets {', '.join(unused)}" if unused else ""))


if __name__ == "__main__":
    main(*sys.argv[1:])
