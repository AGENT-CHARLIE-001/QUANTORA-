"""Revision graph, model drift, role privileges and the disposable migration cycle."""

import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from psycopg import errors
from sqlalchemy import ColumnElement, Connection, Engine, delete, select, text
from sqlalchemy.exc import DBAPIError

from alembic import command
from app.db.models import Base
from tests.db.world import FAILED, TABLES, Row, T, add, build, purge, rows

APP, MIGRATOR = "quantora_app", "quantora_migrator"

READ_ONLY = {
    "principals",
    "api_keys",
    "datasets",
    "accounts",
    "sessions",
    "instruments",
    "observations",
}
# Columns a service transaction may change. Everything absent here is immutable to the app.
MUTABLE = {
    "accounts": {"cash", "replay_at", "revision"},
    "positions": {"state", "open_qty", "closed_at"},
    "previews": {"consumed_at"},
    "command_receipts": {"order_id", "status_code", "response", "committed_at"},
    "threads": {"updated_at"},
    "investigations": set(TABLES["investigations"].columns.keys())
    - {
        "investigation_id",
        "account_id",
        "thread_id",
        "trace_id",
        "mode",
        "dataset_id",
        "created_at",
    },
}

CATALOG = text("""
SELECT c.relname, 'column' AS kind, a.attname AS name,
    format_type(a.atttypid, a.atttypmod) || ' ' || a.attnotnull || ' '
    || coalesce(pg_get_expr(d.adbin, d.adrelid), '') AS definition
FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE c.relkind = 'r' AND c.relnamespace = CAST(CAST(:schema AS text) AS regnamespace)
UNION ALL
SELECT c.relname, 'constraint', k.conname, pg_get_constraintdef(k.oid)
FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid
WHERE k.contype <> 't' AND c.relnamespace = CAST(CAST(:schema AS text) AS regnamespace)
UNION ALL
SELECT tablename, 'index', indexname, indexdef FROM pg_indexes WHERE schemaname = CAST(:schema AS text)
""")


Schema = set[tuple[str, str, str, str]]


def catalog(conn: Connection, schema: str) -> Schema:
    return {
        (table, kind, name, definition.replace(f"{schema}.", "").replace("pg_temp.", ""))
        for table, kind, name, definition in conn.execute(CATALOG, {"schema": schema})
        # Alembic and the LangGraph checkpointer own these.
        if table != "alembic_version" and not table.startswith("checkpoint")
    }


def test_single_head(config: Config) -> None:
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


def test_models_match_migrated_schema(conn: Connection) -> None:
    """Build the models as temporary tables and compare PostgreSQL's own definitions."""
    Base.metadata.create_all(
        conn.execution_options(schema_translate_map={None: "pg_temp"}), checkfirst=False
    )
    temporary = conn.scalar(text("SELECT pg_my_temp_schema()::regnamespace::text"))
    assert isinstance(temporary, str)
    expected = catalog(conn, temporary)
    assert {row[0] for row in expected} == set(TABLES)
    assert catalog(conn, "public") == expected


def test_documented_indexes(conn: Connection) -> None:
    found = {row.name: row.definition for row in conn.execute(CATALOG, {"schema": "public"})}
    for name, fragment in {
        "uq_positions_active": "(account_id, instrument_id, segment) WHERE",
        "ix_rules_as_of": "(account_id, effective_at DESC)",
        "ix_positions_page": "(account_id, opened_at DESC, trade_id DESC)",
        "ix_observations_as_of": "observed_at DESC, available_at DESC)",
        "ix_fills_order": "(order_id, executed_at, fill_id)",
        "ix_ledger_account": "(account_id, posted_at, entry_id)",
        "ix_investigations_queued": "(status, created_at) WHERE",
        "ix_investigations_lease": "(lease_until) WHERE",
    }.items():
        assert fragment in found[name]


@pytest.mark.parametrize("table", [*TABLES, "alembic_version"])
def test_app_privileges_are_exact(conn: Connection, table: str) -> None:
    granted = {
        privilege
        for privilege in (
            "SELECT",
            "INSERT",
            "UPDATE",
            "DELETE",
            "TRUNCATE",
            "REFERENCES",
            "TRIGGER",
        )
        if conn.scalar(
            text("SELECT has_table_privilege(:role, :table, :privilege)"),
            {"role": APP, "table": table, "privilege": privilege},
        )
    }
    if table == "alembic_version":
        assert granted == set()
        return
    assert granted == ({"SELECT"} if table in READ_ONLY else {"SELECT", "INSERT"})
    updatable = {
        column
        for column in TABLES[table].columns.keys()
        if conn.scalar(
            text("SELECT has_column_privilege(:role, :table, :column, 'UPDATE')"),
            {"role": APP, "table": table, "column": column},
        )
    }
    assert updatable == MUTABLE.get(table, set())


def test_role_boundaries(conn: Connection) -> None:
    def scalar(sql: str) -> object:
        return conn.scalar(text(sql), {"app": APP, "migrator": MIGRATOR})

    assert scalar("SELECT has_schema_privilege(:app, 'public', 'USAGE')")
    assert not scalar("SELECT has_schema_privilege(:app, 'public', 'CREATE')")
    assert not scalar("SELECT has_database_privilege(:app, current_database(), 'CREATE')")
    assert not scalar("SELECT pg_has_role(:app, :migrator, 'MEMBER')")
    assert not scalar("SELECT pg_has_role(:migrator, :app, 'MEMBER')")
    assert not scalar(
        "SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls OR rolreplication"
        " FROM pg_roles WHERE rolname = :app"
    )
    # Tables, indexes, sequences and functions belong to the migrator. PUBLIC gets nothing.
    assert conn.execute(
        text("""
        SELECT DISTINCT pg_get_userbyid(relowner)::text FROM pg_class
        WHERE relnamespace = 'public'::regnamespace
        UNION SELECT pg_get_userbyid(proowner)::text FROM pg_proc
        WHERE pronamespace = 'public'::regnamespace""")
    ).scalars().all() == [MIGRATOR]
    assert not scalar("""
        SELECT count(*) FROM pg_class c, aclexplode(c.relacl) acl
        WHERE c.relnamespace = 'public'::regnamespace AND acl.grantee = 0""")
    assert not scalar("""
        SELECT count(*) FROM pg_proc WHERE pronamespace = 'public'::regnamespace
            AND has_function_privilege(:app, oid, 'EXECUTE')""")
    assert not scalar("""
        SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace
            AND relkind = 'S'""")
    assert not scalar("SELECT has_database_privilege(:app, current_database(), 'TEMPORARY')")
    # Restored for the migrator, because the model comparison needs temporary tables.
    assert scalar("SELECT has_database_privilege(:migrator, current_database(), 'TEMPORARY')")


def new_function_is_open_to_the_app(engine: Engine) -> object:
    with engine.connect() as connection:
        connection.execute(text("CREATE FUNCTION probe() RETURNS int LANGUAGE sql AS 'SELECT 1'"))
        return connection.scalar(
            text("SELECT has_function_privilege(:app, 'probe()', 'EXECUTE')"), {"app": APP}
        )  # Closing rolls the function back.


def test_new_functions_are_private(engine: Engine) -> None:
    assert new_function_is_open_to_the_app(engine) is False


def wait_until_blocked_by(writer: Connection) -> None:
    # pg_stat_activity is cached for the rest of a transaction. pg_locks is not.
    blocked = text("""SELECT count(*) FROM pg_locks
        WHERE NOT granted AND pg_backend_pid() = ANY (pg_blocking_pids(pid))""")
    deadline = time.monotonic() + 15
    while not writer.scalar(blocked):
        assert time.monotonic() < deadline, "the migration did not wait for the open write"
        time.sleep(0.02)


@pytest.fixture
def disposable(engine: Engine, config: Config) -> Iterator[Schema]:
    """Permit a downgrade only in the named database. Leaves it empty and at head."""
    with engine.connect() as connection:
        database = connection.scalar(text("SELECT current_database()"))
        if os.environ.get("QUANTORA_DISPOSABLE_DB") != database:
            pytest.skip("drops the schema. Set QUANTORA_DISPOSABLE_DB to a throwaway database name")
        before = catalog(connection, "public")
    yield before
    command.upgrade(config, "head")
    with engine.begin() as connection:
        for table in GUARDED:
            connection.execute(delete(TABLES[table]).where(cycle_row(table)))


def cycle_row(table: str) -> ColumnElement[bool]:
    (key,) = TABLES[table].primary_key
    match: ColumnElement[bool] = key == rows("cycle")[table][key.name]
    return match


# Every other table references one of these, directly or through a parent.
GUARDED = ["principals", "datasets", "instruments"]


@pytest.mark.parametrize("table", GUARDED)
def test_downgrade_refuses_a_populated_table(
    engine: Engine, config: Config, disposable: Schema, table: str
) -> None:
    with engine.begin() as connection:
        add(connection, table, rows("cycle")[table])
    with pytest.raises(DBAPIError, match="refusing to drop a populated schema"):
        command.downgrade(config, "base")
    with engine.connect() as connection:
        assert catalog(connection, "public") == disposable


@pytest.mark.parametrize("table", GUARDED)
def test_downgrade_keeps_a_write_that_commits_while_it_waits(
    engine: Engine, config: Config, disposable: Schema, table: str
) -> None:
    with ThreadPoolExecutor(1) as pool, engine.connect() as writer:
        add(writer, table, rows("cycle")[table])
        downgrade = pool.submit(command.downgrade, config, "base")
        wait_until_blocked_by(writer)
        writer.commit()
        with pytest.raises(DBAPIError, match="refusing to drop a populated schema"):
            downgrade.result(timeout=30)
        assert writer.execute(select(TABLES[table]).where(cycle_row(table))).one()


def test_downgrade_gives_up_on_a_write_that_never_finishes(
    engine: Engine, config: Config, disposable: Schema
) -> None:
    with ThreadPoolExecutor(1) as pool, engine.connect() as writer:
        add(writer, "instruments", rows("cycle")["instruments"])
        downgrade = pool.submit(command.downgrade, config, "base")
        with pytest.raises(DBAPIError) as error:
            downgrade.result(timeout=20)
        assert isinstance(error.value.orig, errors.LockNotAvailable)
        assert catalog(writer, "public") == disposable
        writer.rollback()


def test_migration_cycle_in_disposable_database(
    engine: Engine, config: Config, disposable: Schema
) -> None:
    command.upgrade(config, "head")  # already at head
    command.downgrade(config, "base")
    with engine.connect() as connection:
        assert catalog(connection, "public") == set()
        assert not connection.scalar(
            text("SELECT count(*) FROM pg_proc WHERE pronamespace = 'public'::regnamespace")
        )
        assert not connection.scalar(text("SELECT count(*) FROM pg_default_acl"))
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert catalog(connection, "public") == disposable


JOB = ["principals", "datasets", "accounts", "threads"]
LIVE_STATES: dict[str, Row] = {
    "running": {},
    "queued": {"status": "queued"},
    "needs_clarification": {
        "status": "needs_clarification",
        "pending_field": "stop",
        "lease_owner": None,
        "lease_until": None,
        "deadline_at": None,
    },
    **{
        status: {"status": status, "finished_at": T}
        for status in ("completed", "partial", "cancelled")
    },
}
OLD_FAILED: Row = {"status": "failed", "finished_at": T}


def jobs(connection: Connection) -> list[Row]:
    query = text("SELECT to_jsonb(i) FROM investigations i ORDER BY investigation_id")
    return list(connection.scalars(query))


def revision(connection: Connection) -> object:
    return connection.scalar(text("SELECT version_num FROM alembic_version"))


@pytest.fixture
def account(engine: Engine, disposable: Schema) -> Iterator[Row]:
    """One committed account that may own investigations, with a valid running job to insert."""
    with engine.begin() as connection:
        data = build(connection, "cycle", JOB)
    yield data["investigations"]
    with engine.begin() as connection:
        purge(connection, data["accounts"] | data["instruments"])


@pytest.fixture
def before_error(config: Config, account: Row) -> Row:
    command.downgrade(config, "0001")
    return account


def test_upgrade_keeps_populated_jobs_unchanged(
    engine: Engine, config: Config, disposable: Schema, before_error: Row
) -> None:
    with engine.begin() as connection:
        for state, change in LIVE_STATES.items():
            own = {"investigation_id": f"inv_{state}", "trace_id": f"tr_{state}"}
            add(connection, "investigations", before_error | own | change)
        old = jobs(connection)
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert jobs(connection) == [job | {"error": None} for job in old]
        assert catalog(connection, "public") == disposable
    # No error is stored, so nothing is lost on the way back.
    command.downgrade(config, "0001")
    with engine.connect() as connection:
        assert jobs(connection) == old


def test_upgrade_from_0002_only_closes_new_functions(
    engine: Engine, config: Config, disposable: Schema, account: Row
) -> None:
    with engine.begin() as connection:
        add(connection, "investigations", account)
        before = jobs(connection)
    for _ in range(2):  # Down and up again.
        command.downgrade(config, "0002")
        assert new_function_is_open_to_the_app(engine) is True
        command.upgrade(config, "head")
        assert new_function_is_open_to_the_app(engine) is False
    with engine.connect() as connection:
        assert (jobs(connection), catalog(connection, "public")) == (before, disposable)
        assert revision(connection) == "0003"


def test_upgrade_refuses_a_failed_job_without_a_reason(
    engine: Engine, config: Config, before_error: Row
) -> None:
    with engine.begin() as connection:
        add(connection, "investigations", before_error | OLD_FAILED)
        before = jobs(connection), catalog(connection, "public")
    with pytest.raises(DBAPIError, match="failed investigation has no recorded error"):
        command.upgrade(config, "head")
    with engine.connect() as connection:
        assert (jobs(connection), catalog(connection, "public")) == before
        assert revision(connection) == "0001"


def test_upgrade_sees_a_failure_that_commits_while_it_waits(
    engine: Engine, config: Config, before_error: Row
) -> None:
    with ThreadPoolExecutor(1) as pool, engine.connect() as writer:
        add(writer, "investigations", before_error | OLD_FAILED)
        upgrade = pool.submit(command.upgrade, config, "head")
        wait_until_blocked_by(writer)
        writer.commit()
        with pytest.raises(DBAPIError, match="failed investigation has no recorded error"):
            upgrade.result(timeout=30)
        assert revision(writer) == "0001"


def test_downgrade_refuses_to_lose_a_stored_error(
    engine: Engine, config: Config, account: Row
) -> None:
    with engine.begin() as connection:
        add(connection, "investigations", account | FAILED)
        before = jobs(connection), catalog(connection, "public")
    with pytest.raises(DBAPIError, match="refusing to drop stored investigation errors"):
        command.downgrade(config, "0001")
    with engine.connect() as connection:
        assert (jobs(connection), catalog(connection, "public")) == before
        assert revision(connection) == "0003"


def test_downgrade_sees_an_error_that_commits_while_it_waits(
    engine: Engine, config: Config, account: Row
) -> None:
    with ThreadPoolExecutor(1) as pool, engine.connect() as writer:
        add(writer, "investigations", account | FAILED)
        downgrade = pool.submit(command.downgrade, config, "0001")
        wait_until_blocked_by(writer)
        writer.commit()
        with pytest.raises(DBAPIError, match="refusing to drop stored investigation errors"):
            downgrade.result(timeout=30)
        assert revision(writer) == "0003"


@pytest.mark.parametrize("target", ["0002", "0001"])
def test_error_column_change_gives_up_on_a_write_that_never_finishes(
    engine: Engine, config: Config, account: Row, target: str
) -> None:
    move = command.upgrade if target == "0002" else command.downgrade
    if target == "0002":
        command.downgrade(config, "0001")
    with ThreadPoolExecutor(1) as pool, engine.connect() as writer:
        add(writer, "investigations", account)
        change = pool.submit(move, config, target)
        with pytest.raises(DBAPIError) as error:
            change.result(timeout=20)
        assert isinstance(error.value.orig, errors.LockNotAvailable)
        assert revision(writer) == ("0001" if target == "0002" else "0003")
        writer.rollback()
