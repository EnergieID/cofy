"""The `cofy-dispatcher` command: run one community's dispatcher as its own process.

    cofy-dispatcher community.yaml --signal p50=forecast/price

The community's settings file is the same one the runner serves. The store comes from
`COFY_STORE_DSN` / `COFY_STORE_SCHEMA`, the secrets' decryption key from
`COFY_DISPATCHER_SECRETS_DECRYPTION_KEY`. Until the broker integration lands, the only channel is
`--channel simulate`: a simulated device per asset, for the demo and failure tests.
"""

import argparse
import asyncio
import datetime as dt
import logging
import os
import signal
import sys
from pathlib import Path
from typing import Protocol, runtime_checkable

import isodate
import yaml
from cofy.api import DECRYPTION_KEY, CofyAPI, SourceError
from cofy.api.families import default_state
from cofy.dispatch import SimulatedChannel
from cofy.modules.discovery import discover_all_types
from cofy.modules.dispatch import DispatchModule
from cofy.store import StoreSettings

from .dispatcher import CommunityDispatcher, DispatcherSettings

logger = logging.getLogger(__name__)

DECRYPTION_KEY_ENV_VAR = "COFY_DISPATCHER_SECRETS_DECRYPTION_KEY"


@runtime_checkable
class _LifecycleChannel(Protocol):
    """A channel with its own start/stop, such as the broker's (which provisions and verifies first)."""

    async def start(self) -> None: ...

    async def stop(self) -> None: ...


def parse_signal(argument: str) -> tuple[str, str]:
    """A `--signal` argument as its (column, series id) pair."""
    column, separator, series_id = argument.partition("=")
    if not separator or not column or not series_id:
        raise argparse.ArgumentTypeError(f"a signal is COLUMN=SERIES_ID, got {argument!r}")
    return column, series_id


def build(settings_path: Path, channel_name: str, tick: dt.timedelta, signals: dict[str, str]) -> CommunityDispatcher:
    """Build the dispatcher from a community settings file, the environment, and the command line."""
    discover_all_types()
    settings = yaml.safe_load(settings_path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        raise ValueError(f"{settings_path} must be a YAML mapping")
    context = {DECRYPTION_KEY: os.environ.get(DECRYPTION_KEY_ENV_VAR) or None}
    app = CofyAPI.create(settings, context=context)
    module = next((m for m in app.modules if isinstance(m, DispatchModule)), None)
    if module is None:
        raise ValueError(f"{settings_path} has no dispatch module, so there is nothing to dispatch")
    store = StoreSettings.from_env()
    now = lambda: dt.datetime.now(dt.UTC)  # noqa: E731
    if channel_name == "simulate":
        assets = {asset.name: asset for group in module.groups for asset in group.assets}
        channel = SimulatedChannel.with_devices(
            {name: default_state(asset.capability()).model_dump(mode="json") for name, asset in assets.items()}, now
        )
    elif channel_name == "broker":
        from cofy.integrations.cofy_broker import CofyBrokerIntegration

        broker = next((i for i in app.integrations if isinstance(i, CofyBrokerIntegration)), None)
        if broker is None:
            raise ValueError(f"{settings_path} has no cofy_broker integration, so there is no broker channel")
        channel = broker.channel()
    else:
        raise ValueError(f"unknown channel {channel_name!r}")
    return CommunityDispatcher(DispatcherSettings(cofy=app, store=store, channel=channel, tick=tick, signals=signals))


async def _run(dispatcher: CommunityDispatcher) -> None:
    loop = asyncio.get_running_loop()
    for received in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(received, dispatcher.stop)
    # a channel may need starting, such as the broker's (which provisions and verifies the ACLs first)
    channel = dispatcher.settings.channel
    if isinstance(channel, _LifecycleChannel):
        await channel.start()
    try:
        await dispatcher.run()
    finally:
        if isinstance(channel, _LifecycleChannel):
            await channel.stop()
        await dispatcher.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cofy-dispatcher", description=__doc__)
    parser.add_argument("settings", type=Path, help="The community's settings YAML, as the runner serves it.")
    parser.add_argument(
        "--channel",
        choices=["simulate", "broker"],
        default="simulate",
        help="The device channel to run over: the simulated devices, or the cofy_broker integration's MQTT channel.",
    )
    parser.add_argument("--tick", default="PT15S", help="The tick cadence, an ISO 8601 duration; PT15S by default.")
    parser.add_argument(
        "--signal",
        type=parse_signal,
        action="append",
        default=[],
        metavar="COLUMN=SERIES_ID",
        help="A signal column the strategies read, and the series id it is stored under; repeatable.",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        tick = isodate.parse_duration(args.tick)
        if not isinstance(tick, dt.timedelta) or tick <= dt.timedelta(0):
            raise ValueError
    except (isodate.ISO8601Error, ValueError):
        print(
            f"--tick must be a positive ISO 8601 duration without months or years, got {args.tick!r}", file=sys.stderr
        )
        return 2
    try:
        dispatcher = build(args.settings, args.channel, tick, dict(args.signal))
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    try:
        asyncio.run(_run(dispatcher))
    except (RuntimeError, SourceError) as error:
        # the advisory lock is held by a live dispatcher, or the broker's ACLs drifted: a startup
        # failure, not a crash
        print(error, file=sys.stderr)
        return 1
    return 0
