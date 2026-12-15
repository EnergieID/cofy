"""The cofy-dispatcher command: argument parsing and the build/startup failures, without running the loop."""

import argparse
import asyncio
import datetime as dt
import os

import pytest
from cofy.dispatch import SimulatedChannel

import tests.cofy.dispatcher.stubs as _stubs  # noqa: F401  (registers the test device and relay)
from cofy.dispatcher.cli import build, main, parse_signal

SETTINGS = """
type: cofy_api
integrations:
  - type: test_device
    name: broker
assets:
  - type: test_relay
    name: pv
    integration: { name: broker }
modules:
  - type: dispatch
    name: default
    groups:
      - type: dispatch_group
        name: pv
        assets: [{ type: asset, name: pv }]
        strategy:
          type: threshold
          signal: p50
          below: -50
          active: { kind: power_limit, percent: 0 }
          inactive: { kind: power_limit, percent: 100 }
"""

NO_DISPATCH = """
type: cofy_api
modules: []
"""


def write(tmp_path, text: str):
    path = tmp_path / "community.yaml"
    path.write_text(text)
    return path


def test_parse_signal():
    assert parse_signal("p50=forecast/price") == ("p50", "forecast/price")
    with pytest.raises(argparse.ArgumentTypeError):
        parse_signal("p50")
    with pytest.raises(argparse.ArgumentTypeError):
        parse_signal("=forecast/price")


def test_build_makes_a_dispatcher_with_a_simulated_device_per_asset(tmp_path, monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    dispatcher = build(write(tmp_path, SETTINGS), "simulate", dt.timedelta(seconds=15), {"p50": "forecast/price"})
    assert dispatcher._settings.signals == {"p50": "forecast/price"}
    channel = dispatcher._settings.channel
    assert isinstance(channel, SimulatedChannel) and set(channel.devices) == {"pv"}
    assert dispatcher._settings.channel.available


def test_build_refuses_a_settings_file_without_a_dispatch_module(tmp_path, monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    with pytest.raises(ValueError, match="no dispatch module"):
        build(write(tmp_path, NO_DISPATCH), "simulate", dt.timedelta(seconds=15), {})


def test_build_refuses_an_unknown_channel(tmp_path, monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    with pytest.raises(ValueError, match="unknown channel"):
        build(write(tmp_path, SETTINGS), "mqtt", dt.timedelta(seconds=15), {})


def test_main_rejects_a_bad_tick(tmp_path, monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    assert main([str(write(tmp_path, SETTINGS)), "--tick", "P1M"]) == 2
    assert main([str(write(tmp_path, SETTINGS)), "--tick", "nonsense"]) == 2


def test_main_fails_without_a_store_dsn(tmp_path, monkeypatch):
    monkeypatch.delenv("COFY_STORE_DSN", raising=False)
    monkeypatch.delenv("COFY_STORE_SCHEMA", raising=False)
    assert main([str(write(tmp_path, SETTINGS))]) == 1


def test_main_fails_on_a_missing_settings_file(tmp_path, monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    assert main([str(tmp_path / "nope.yaml")]) == 1


def test_main_rejects_a_bad_signal_argument(tmp_path, monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    with pytest.raises(SystemExit):
        main([str(write(tmp_path, SETTINGS)), "--signal", "p50"])


def test_build_refuses_a_non_mapping_settings_file(tmp_path, monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    with pytest.raises(ValueError, match="must be a YAML mapping"):
        build(write(tmp_path, "- just\n- a\n- list\n"), "simulate", dt.timedelta(seconds=15), {})


def test_main_returns_1_when_another_dispatcher_holds_the_lock(tmp_path, monkeypatch):
    """The advisory lock held by a live dispatcher is a startup failure with exit code 1, not a crash."""
    import asyncpg

    from cofy.dispatcher import lock_key

    dsn = os.environ.get("COFY_STORE_TEST_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")

    async def reachable() -> bool:
        try:
            connection = await asyncpg.connect(dsn.replace("+asyncpg", ""))
        except (OSError, asyncpg.PostgresError):
            return False
        await connection.close()
        return True

    if not asyncio.run(reachable()):
        pytest.skip("no Postgres reachable on COFY_STORE_TEST_DSN")
    monkeypatch.setenv("COFY_STORE_DSN", dsn)
    monkeypatch.setenv("COFY_STORE_SCHEMA", "public")

    async def hold():
        connection = await asyncpg.connect(dsn.replace("+asyncpg", ""))
        held = await connection.fetchval("SELECT pg_try_advisory_lock($1)", lock_key("public"))
        assert held
        try:
            # main() runs the dispatcher to the lock and gets RuntimeError back as exit code 1
            return await asyncio.to_thread(main, [str(write(tmp_path, SETTINGS))])
        finally:
            await connection.fetchval("SELECT pg_advisory_unlock($1)", lock_key("public"))
            await connection.close()

    assert asyncio.run(hold()) == 1


def test_asyncpg_dsn_rejects_other_drivers():
    from cofy.dispatcher.dispatcher import _asyncpg_dsn

    assert _asyncpg_dsn("postgresql+psycopg://u:p@h/db") is None
    assert _asyncpg_dsn("postgresql+asyncpg://u:p@h/db") == "postgresql://u:p@h/db"


POWERMINE_SETTINGS = """
type: cofy_api
integrations:
  - type: powermine
    host: legacy-broker.local
    username: acme-listen
    password: { value: pw }
    signal_sources: [sig-1/PUB/CH1]
assets:
  - type: legacy_relay
    name: pv
    prefixes: [aabbccddeeff]
modules:
  - type: dispatch
    name: default
    groups:
      - type: dispatch_group
        name: pv
        assets: [{ type: asset, name: pv }]
        strategy:
          type: threshold
          signal: p50
          below: -50
          active: { kind: power_limit, percent: 0 }
          inactive: { kind: power_limit, percent: 100 }
"""


def test_build_makes_a_shadow_channel_for_the_powermine_integration(tmp_path, monkeypatch):
    from cofy.integrations.powermine.channel import PowerMineChannel

    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    dispatcher = build(
        write(tmp_path, POWERMINE_SETTINGS), "powermine", dt.timedelta(seconds=15), {"p50": "forecast/ecopower"}
    )
    assert isinstance(dispatcher.settings.channel, PowerMineChannel)


def test_build_refuses_powermine_without_the_integration(tmp_path, monkeypatch):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    with pytest.raises(ValueError, match="no powermine integration"):
        build(write(tmp_path, SETTINGS), "powermine", dt.timedelta(seconds=15), {})


def test_main_compare_rejects_a_bad_from_and_an_inverted_window(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("COFY_STORE_DSN", "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres")
    settings = write(tmp_path, SETTINGS)
    assert main([str(settings), "--compare", "powermine/signal/sig-1", "--from", "not-a-date"]) == 1
    assert "not-a-date" in capsys.readouterr().err
    assert (
        main(
            [
                str(settings),
                "--compare",
                "s",
                "--from",
                "2026-12-11T00:00:00+00:00",
                "--to",
                "2026-12-10T00:00:00+00:00",
            ]
        )
        == 1
    )
    assert "must be before" in capsys.readouterr().err
