"""Tests against a real Postgres, because the point is SQL semantics (upserts, DISTINCT ON, partitions).

Set COFY_STORE_TEST_DSN to point elsewhere; without a reachable Postgres these tests skip.
"""

import asyncio
import datetime as dt
import os
import subprocess
import sys
import uuid
from pathlib import Path

import narwhals as nw
import pytest
import pytest_asyncio

from cofy.store import PostgresSeriesRepository, SeriesRecorder, SeriesRow, StoreSettings, create_engine
from cofy.store.cli import migrate

QUARTER = dt.timedelta(minutes=15)
START = dt.datetime(2026, 12, 8, 10, tzinfo=dt.UTC)
ISSUED = dt.datetime(2026, 12, 8, 9, tzinfo=dt.UTC)
TEST_DSN = "postgresql+asyncpg://postgres:postgres@localhost:54329/postgres"


def settings() -> StoreSettings:
    return StoreSettings(
        dsn=os.environ.get("COFY_STORE_TEST_DSN", TEST_DSN), schema=f"store_test_{uuid.uuid4().hex[:12]}"
    )


async def reachable(dsn: str) -> bool:
    import asyncpg

    try:
        connection = await asyncpg.connect(dsn.replace("+asyncpg", ""))
    except (OSError, asyncpg.PostgresError):
        return False
    await connection.close()
    return True


def frame(data: dict) -> nw.DataFrame:
    return nw.from_dict(data, backend="polars")


@pytest_asyncio.fixture
async def store():
    import asyncpg

    store_settings = settings()
    if not await reachable(store_settings.dsn):
        pytest.skip("no Postgres reachable on COFY_STORE_TEST_DSN")
    try:
        # alembic's env runs its own asyncio.run; give it a thread with a fresh loop
        await asyncio.to_thread(migrate, store_settings)
        engine = create_engine(store_settings)
        try:
            yield PostgresSeriesRepository(engine, store_settings.schema)
        finally:
            await engine.dispose()
    finally:
        # also on failure, so a broken test does not leak its schema
        connection = await asyncpg.connect(store_settings.dsn.replace("+asyncpg", ""))
        await connection.execute(f'DROP SCHEMA IF EXISTS "{store_settings.schema}" CASCADE')
        await connection.close()


def rows(*timestamps: dt.datetime, **columns) -> list[SeriesRow]:
    return [SeriesRow(timestamp, ISSUED, dict(columns)) for timestamp in timestamps]


@pytest.mark.asyncio
async def test_migrations_from_empty_apply_twice():
    store_settings = settings()
    if not await reachable(store_settings.dsn):
        pytest.skip("no Postgres reachable on COFY_STORE_TEST_DSN")

    # the shipped command, exactly as a one-off container would run it: twice is a no-op, not an error
    environment = dict(os.environ, COFY_STORE_DSN=store_settings.dsn, COFY_STORE_SCHEMA=store_settings.schema)
    command = Path(sys.executable).parent / "cofy-store-migrate"
    for _ in range(2):
        subprocess.run([str(command)], env=environment, check=True)

    engine = create_engine(store_settings)
    repository = PostgresSeriesRepository(engine, store_settings.schema)
    await repository.save("s", rows(START, value=1.0))
    assert len(await repository.read("s", START, START + QUARTER)) == 1
    await engine.dispose()


@pytest.mark.asyncio
async def test_a_source_output_round_trips_with_issue_time(store):
    recorder = SeriesRecorder(store)
    await recorder.save(
        "elia/ods162",
        frame({"timestamp": [START, START + QUARTER], "value": [21.0, 22.0], "p10": [19.0, 20.0]}),
        ISSUED,
    )

    result = await recorder.read("elia/ods162", START, START + 2 * QUARTER)

    assert result["timestamp"].to_list() == [START, START + QUARTER]
    assert result["value"].to_list() == [21.0, 22.0]
    assert result["p10"].to_list() == [19.0, 20.0]
    assert await recorder.latest_issue("elia/ods162") == ISSUED


@pytest.mark.asyncio
async def test_as_of_replays_what_was_known_then(store):
    await store.save("s", rows(START, START + QUARTER, value=21.0))
    revision = ISSUED + dt.timedelta(minutes=30)
    await store.save(
        "s",
        [
            SeriesRow(START, revision, {"value": 25.0}),
            SeriesRow(START + QUARTER, revision, {"value": 26.0}),
        ],
    )

    latest = await store.read("s", START, START + 2 * QUARTER)
    known_at_first_issue = await store.read("s", START, START + 2 * QUARTER, as_of=ISSUED + dt.timedelta(minutes=1))

    assert [row.columns["value"] for row in latest] == [25.0, 26.0]
    assert [row.issued_at for row in known_at_first_issue] == [ISSUED, ISSUED]
    assert [row.columns["value"] for row in known_at_first_issue] == [21.0, 21.0]


@pytest.mark.asyncio
async def test_reading_before_any_issue_returns_nothing(store):
    await store.save("s", rows(START, value=1.0))

    assert await store.read("s", START, START + QUARTER, as_of=ISSUED - dt.timedelta(seconds=1)) == []


@pytest.mark.asyncio
async def test_the_same_timestamp_and_issue_replaces_the_stored_row(store):
    await store.save("s", rows(START, value=21.0))
    await store.save("s", rows(START, value=22.0))

    result = await store.read("s", START, START + QUARTER)
    assert result == [SeriesRow(START, ISSUED, {"value": 22.0})]


@pytest.mark.asyncio
async def test_a_later_revision_that_names_fewer_columns_supersedes_the_older_one(store):
    recorder = SeriesRecorder(store)
    await recorder.save("s", frame({"timestamp": [START], "value": [21.0], "p10": [19.0]}), ISSUED)
    later = ISSUED + dt.timedelta(minutes=30)
    await recorder.save("s", frame({"timestamp": [START], "value": [22.0]}), later)

    latest = await recorder.read("s", START, START + QUARTER)
    known_before = await recorder.read("s", START, START + QUARTER, as_of=ISSUED)

    # the latest issue is what is known; it did not name p10, so p10 is simply absent
    assert latest["value"].to_list() == [22.0]
    assert "p10" not in latest.columns
    # the older revision is still exactly what was known then
    assert known_before["p10"].to_list() == [19.0]


@pytest.mark.asyncio
async def test_reads_cross_a_month_boundary(store):
    late = dt.datetime(2026, 1, 31, 23, 45, tzinfo=dt.UTC)
    early = dt.datetime(2026, 2, 1, 0, 0, tzinfo=dt.UTC)
    await store.save("s", rows(late, early, value=1.0))

    result = await store.read("s", late, early + QUARTER)
    assert [row.timestamp for row in result] == [late, early]


@pytest.mark.asyncio
async def test_saving_no_rows_is_a_no_op(store):
    await store.save("s", [])

    assert await store.read("s", START, START + QUARTER) == []


@pytest.mark.asyncio
async def test_the_repository_built_from_settings_uses_the_settings_schema():
    store_settings = settings()
    if not await reachable(store_settings.dsn):
        pytest.skip("no Postgres reachable on COFY_STORE_TEST_DSN")
    await asyncio.to_thread(migrate, store_settings)

    engine = create_engine(store_settings)
    repository = PostgresSeriesRepository.from_settings(store_settings, engine)
    try:
        await repository.save("s", rows(START, value=1.0))
        assert len(await repository.read("s", START, START + QUARTER)) == 1
    finally:
        await engine.dispose()

    import asyncpg

    connection = await asyncpg.connect(store_settings.dsn.replace("+asyncpg", ""))
    await connection.execute(f'DROP SCHEMA "{store_settings.schema}" CASCADE')
    await connection.close()


def test_the_cli_without_a_dsn_fails_cleanly(capsys):
    from cofy.store.cli import main

    environment_backup = dict(os.environ)
    try:
        os.environ.pop("COFY_STORE_DSN", None)
        assert main() == 1
        assert "COFY_STORE_DSN" in capsys.readouterr().err
    finally:
        os.environ.clear()
        os.environ.update(environment_backup)


@pytest.mark.asyncio
async def test_duplicate_timestamp_and_issue_in_one_save_keeps_the_last(store):
    await store.save("s", [SeriesRow(START, ISSUED, {"value": 1.0}), SeriesRow(START, ISSUED, {"value": 2.0})])

    assert await store.read("s", START, START + QUARTER) == [SeriesRow(START, ISSUED, {"value": 2.0})]


@pytest.mark.asyncio
async def test_concurrent_first_writes_to_the_same_new_month_both_land():
    """Regression: the partition DDL used to run inside the insert transaction, so a writer
    that lost the 42P07 race aborted its own insert with it."""
    import asyncpg

    store_settings = settings()
    if not await reachable(store_settings.dsn):
        pytest.skip("no Postgres reachable on COFY_STORE_TEST_DSN")
    await asyncio.to_thread(migrate, store_settings)

    engine_a = create_engine(store_settings)
    engine_b = create_engine(store_settings)
    # separate repositories, like two processes: both see the month as new and race the DDL
    repos = [
        PostgresSeriesRepository(engine_a, store_settings.schema),
        PostgresSeriesRepository(engine_b, store_settings.schema),
    ]
    month = dt.datetime(2031, 5, 1, tzinfo=dt.UTC)
    try:
        await asyncio.gather(
            repos[0].save("a", [SeriesRow(month, ISSUED, {"value": 1.0})]),
            repos[1].save("b", [SeriesRow(month, ISSUED, {"value": 2.0})]),
        )
        assert len(await repos[0].read("a", month, month + QUARTER)) == 1
        assert len(await repos[1].read("b", month, month + QUARTER)) == 1
    finally:
        await engine_a.dispose()
        await engine_b.dispose()
        connection = await asyncpg.connect(store_settings.dsn.replace("+asyncpg", ""))
        await connection.execute(f'DROP SCHEMA IF EXISTS "{store_settings.schema}" CASCADE')
        await connection.close()


@pytest.mark.asyncio
async def test_an_empty_series_reads_as_no_rows(store):
    assert await store.read("nothing", START, START + QUARTER) == []
